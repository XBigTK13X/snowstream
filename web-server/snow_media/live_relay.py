from dataclasses import dataclass, field
import os
from secrets import token_urlsafe
from threading import Event, Lock, RLock, Thread
from time import monotonic
from uuid import uuid4

import requests

from snow_media.live_pipeline import (
    START_TIMEOUT, LiveError, LiveProcess,
    ingest_command, output_command, output_details, probe_ingest, source_failure,
)
from snow_media.planner import create_plan


RECONNECT_GRACE = 6
CONNECT_TIMEOUT = 20
DISCOVERY_TTL = 300
FAILURE_TTL = 90
STALL_TIMEOUT = 18


@dataclass
class Grant:
    token: str
    output: object
    tracks: dict
    plan: object
    audio_index: int
    subtitle_index: int
    expires_at: float
    export_id: str | None = None
    failure_reported: bool = False
    connections: set = field(default_factory=set)


@dataclass
class Output:
    process: LiveProcess
    container: str
    grants: dict = field(default_factory=dict)


@dataclass
class Channel:
    ingest: LiveProcess
    ready: Event = field(default_factory=Event)
    streams: list = field(default_factory=list)
    info: dict = field(default_factory=dict)
    outputs: dict = field(default_factory=dict)
    pending: int = 0
    error: LiveError | None = None


@dataclass
class Source:
    lock: RLock = field(default_factory=RLock)
    channels: dict = field(default_factory=dict)
    grants: dict = field(default_factory=dict)
    exports: dict = field(default_factory=dict)
    failures: dict = field(default_factory=dict)
    deleted: bool = False
    settings_saved: bool = False
    slots: int | None = None
    discovered: int | None = None
    discovery_key: str | None = None
    discovery_expires_at: float = 0
    discovery_ready: Event = field(default_factory=Event)


class LiveRelay:
    def __init__(self):
        self.lock = Lock()
        self.sources = {}
        self.sweeper = None
        self.shutdown = Event()

    def get_source(self, source_id):
        with self.lock:
            if not self.sweeper:
                self.sweeper = Thread(target=self.sweep, daemon=True)
                self.sweeper.start()
            return self.sources.setdefault(source_id, Source())

    def capacity(self, state, source, wait=True):
        with state.lock:
            configured = state.slots if state.settings_saved else source.slots
            if configured is not None or source.kind != "HdHomeRun":
                return configured
            if state.discovery_key != source.url or monotonic() >= state.discovery_expires_at:
                state.discovery_key = source.url
                state.discovered = None
                state.discovery_expires_at = monotonic() + DISCOVERY_TTL
                state.discovery_ready = Event()
                Thread(
                    target=self.discover, args=(state, source.url, state.discovery_ready), daemon=True,
                ).start()
            ready = state.discovery_ready
        if wait:
            ready.wait(5)
        with state.lock:
            if state.settings_saved and state.slots is not None:
                return state.slots
            return state.discovered if state.discovery_key == source.url else None

    def discover(self, state, url, ready):
        count = None
        try:
            with requests.get(f"{url.rstrip('/')}/discover.json", timeout=(2, 2)) as response:
                response.raise_for_status()
                value = response.json().get("TunerCount")
                if type(value) is int and value > 0:
                    count = value
        except (requests.RequestException, ValueError, AttributeError):
            pass
        finally:
            with state.lock:
                if state.discovery_ready is ready:
                    state.discovered = count
                ready.set()

    def usage(self, source):
        state = self.get_source(source.id)
        capacity = self.capacity(state, source, wait=False)
        with state.lock:
            return {
                "stream_source_id": source.id,
                "active_channel_count": len(state.channels),
                "effective_capacity": capacity,
                "capacity_pending": (
                    source.kind == "HdHomeRun" and capacity is None and not state.discovery_ready.is_set()
                ),
            }

    def update_source(self, source_id, slots):
        state = self.get_source(source_id)
        with state.lock:
            state.settings_saved = True
            state.slots = slots

    def begin(self, streamable, profile, audio_index=None, subtitle_index=None, export_id=None):
        source = streamable.stream_source
        state = self.get_source(source.id)
        key = streamable.url
        token = f"{source.id}.{token_urlsafe(24)}"
        deadline = monotonic() + START_TIMEOUT
        with state.lock:
            channel = state.channels.get(key)
            if channel:
                channel.pending += 1
        if not channel:
            self.capacity(state, source)
            with state.lock:
                if state.deleted or self.shutdown.is_set():
                    raise source_failure()
                channel = state.channels.get(key)
                if not channel:
                    configured = state.slots if state.settings_saved else source.slots
                    capacity = configured
                    if configured is None and source.kind == "HdHomeRun" and state.discovery_key == source.url:
                        capacity = state.discovered
                    if capacity is not None and len(state.channels) >= capacity:
                        raise LiveError(
                            409, "stream_source_slots_full", "All streaming slots are in use for this source.",
                            slots_in_use=len(state.channels), slot_limit=capacity,
                        )
                    if not streamable.url or not streamable.url.startswith(("http://", "https://")):
                        raise source_failure()
                    log_name = f"live-s{source.id}-c{streamable.id}-{uuid4().hex[:10]}-ingest.log"
                    channel = Channel(LiveProcess(source.kind, log_name))
                    state.channels[key] = channel
                    Thread(target=self.start_channel, args=(state, key, channel), daemon=True).start()
                channel.pending += 1
        try:
            if not channel.ready.wait(max(0, deadline - monotonic())):
                error = LiveError(504, "stream_source_start_timeout", "The live source did not deliver playable media in time.")
                with state.lock:
                    self.drop_channel(state, key, channel, error)
                raise channel.error or error
            if channel.error:
                raise channel.error

            plan = create_plan(profile, channel.info)
            audio, subtitles, audio_index, subtitle_index, tracks = output_details(
                channel.streams, channel.info, plan, audio_index, subtitle_index,
            )
            output_key = (
                plan.transcode_container, plan.transcode_video_codec, plan.transcode_audio_codec,
                plan.video_filter_kind, plan.transcode_bit_rate, audio_index, subtitle_index,
            )
            with state.lock:
                if state.channels.get(key) is not channel:
                    raise channel.error or source_failure()
                grant = state.exports.get(export_id) if export_id else None
                if grant:
                    output = grant.output
                else:
                    output = channel.outputs.get(output_key)
                    if not output:
                        log_prefix = channel.ingest.log_name.removesuffix("-ingest.log")
                        log_name = f"{log_prefix}-{plan.transcode_container}-{uuid4().hex[:8]}.log"
                        output = Output(LiveProcess(log_name=log_name), plan.transcode_container)
                        channel.outputs[output_key] = output
                        Thread(
                            target=self.start_output,
                            args=(state, key, channel, output_key, output, plan, audio, subtitles, audio_index, subtitle_index),
                            daemon=True,
                        ).start()
                    grant = Grant(token, output, tracks, plan, audio_index, subtitle_index, float("inf"), export_id)
                    state.grants[token] = grant
                    output.grants[token] = grant
                    if export_id:
                        state.exports[export_id] = grant
                token = grant.token
            if not output.process.ready.wait(START_TIMEOUT):
                error = LiveError(504, "stream_output_start_timeout", "The relay did not produce a playable stream in time.")
                with state.lock:
                    self.drop_output(state, channel, output_key, output, error)
                raise output.process.error or error
            if output.process.stopped.is_set():
                raise output.process.error or output.process.output_failure()
            with state.lock:
                if state.grants.get(token) is not grant:
                    raise output.process.error or source_failure()
                grant.expires_at = monotonic() + CONNECT_TIMEOUT
            return grant
        finally:
            with state.lock:
                channel.pending -= 1
                self.prune(state, key, channel)

    def start_channel(self, state, key, channel):
        ingest = channel.ingest
        try:
            ingest.start(ingest_command(key), lambda: self.channel_exited(state, key, channel))
            if not ingest.ready.wait(START_TIMEOUT) or ingest.stopped.is_set():
                raise ingest.error or source_failure()
            feed = ingest.fanout.subscribe()
            if not feed:
                raise source_failure()
            try:
                sample = []
                sample_deadline = monotonic() + 1.5
                while monotonic() < sample_deadline:
                    chunk = feed.read(timeout=max(0, sample_deadline - monotonic()))
                    if not chunk:
                        break
                    sample.append(chunk)
            finally:
                feed.close()
            if ingest.input_error:
                raise ingest.input_error
            channel.streams, channel.info = probe_ingest(b"".join(sample), ingest.record)
            ingest.record(f"Input probe found {len(channel.streams)} streams")
        except LiveError as error:
            with state.lock:
                self.drop_channel(state, key, channel, error)
        finally:
            channel.ready.set()

    def start_output(self, state, key, channel, output_key, output, plan, audio, subtitles, audio_index, subtitle_index):
        process = output.process
        process.open_log()
        process.record(f"Using ingest log {channel.ingest.log_name}")
        feed = None
        caption_feed = None
        captions = None
        try:
            with channel.ingest.fanout.condition:
                feed = channel.ingest.fanout.subscribe()
                if any(track["index"] is None for track in subtitles):
                    caption_feed = channel.ingest.fanout.subscribe()
            if not feed:
                raise source_failure()
            if caption_feed:
                captions = (*os.pipe(), caption_feed)
            command = output_command(plan, audio, subtitles, audio_index, subtitle_index, captions[0] if captions else None)
        except (LiveError, OSError) as error:
            if feed:
                feed.close()
            if caption_feed:
                caption_feed.close()
            if captions:
                os.close(captions[0])
                os.close(captions[1])
            process.record(f"Could not prepare the output: {error}")
            process.error = process.annotate(error if isinstance(error, LiveError) else process.output_failure())
            self.output_exited(state, key, channel, output_key, output)
            process.close_log()
            return
        process.start(
            command, lambda: self.output_exited(state, key, channel, output_key, output),
            feed=feed, captions=captions,
        )

    def channel_exited(self, state, key, channel):
        with state.lock:
            self.drop_channel(state, key, channel, channel.ingest.error or source_failure())

    def output_exited(self, state, key, channel, output_key, output):
        with state.lock:
            self.drop_output(state, channel, output_key, output, output.process.error)
            self.prune(state, key, channel)

    def find_grant(self, token):
        source_id, _, _ = token.partition(".")
        with self.lock:
            return self.sources.get(int(source_id)) if source_id.isascii() and source_id.isdigit() and len(source_id) < 12 else None

    def get_grant(self, token, loop=None):
        state = self.find_grant(token)
        if state:
            with state.lock:
                grant = state.grants.get(token)
                if grant and (grant.connections or monotonic() < grant.expires_at):
                    if grant.output.process.error:
                        raise grant.output.process.error
                    if loop is None:
                        return grant, None
                    subscription = grant.output.process.fanout.subscribe(loop)
                    if subscription:
                        grant.connections.add(subscription)
                        grant.expires_at = float("inf")
                        return grant, subscription
                    raise LiveError(503, "stream_reconnect_pending", "The live stream is waiting for a keyframe.")
                failure = state.failures.get(token)
                if failure and monotonic() < failure[0]:
                    raise failure[1]
        raise LiveError(404, "stream_grant_expired", "This live playback session has expired.")

    def report_player_failure(self, token, player, message):
        state = self.find_grant(token)
        if state:
            with state.lock:
                grant = state.grants.get(token)
                if grant and not grant.failure_reported:
                    grant.failure_reported = True
                    report = " ".join(f"{player}: {message}".split())
                    grant.output.process.record(f"Client playback failure ({report})")

    def disconnect(self, grant, subscription):
        subscription.close()
        state = self.find_grant(grant.token)
        if state:
            with state.lock:
                if subscription in grant.connections:
                    grant.connections.remove(subscription)
                    if not grant.connections:
                        grant.expires_at = monotonic() + RECONNECT_GRACE

    def close(self, token):
        state = self.find_grant(token)
        if state:
            with state.lock:
                grant = state.grants.get(token)
                if grant:
                    self.drop_grant(state, grant)
                    for key, channel in list(state.channels.items()):
                        self.prune(state, key, channel)

    def drop_grant(self, state, grant):
        state.grants.pop(grant.token, None)
        grant.output.grants.pop(grant.token, None)
        if grant.export_id:
            state.exports.pop(grant.export_id, None)
        for subscription in grant.connections:
            subscription.close()
        grant.connections.clear()

    def drop_output(self, state, channel, key, output, error=None):
        if channel.outputs.get(key) is output:
            channel.outputs.pop(key)
            output.process.stop(error)
            if error:
                error = output.process.annotate(error)
            for grant in list(output.grants.values()):
                if error:
                    state.failures[grant.token] = (monotonic() + FAILURE_TTL, error)
                self.drop_grant(state, grant)

    def drop_channel(self, state, key, channel, error=None):
        if state.channels.get(key) is channel:
            state.channels.pop(key)
            channel.error = channel.ingest.annotate(error or source_failure())
            channel.ingest.stop(error)
            for output_key, output in list(channel.outputs.items()):
                self.drop_output(state, channel, output_key, output, channel.error if error else None)
            channel.ready.set()

    def prune(self, state, key, channel):
        for output_key, output in list(channel.outputs.items()):
            if not output.grants:
                self.drop_output(state, channel, output_key, output)
        if not channel.outputs and not channel.pending:
            self.drop_channel(state, key, channel)

    def delete_source(self, source_id):
        state = self.get_source(source_id)
        with state.lock:
            state.deleted = True
            for key, channel in list(state.channels.items()):
                self.drop_channel(state, key, channel)

    def sweep(self):
        while not self.shutdown.wait(1):
            with self.lock:
                sources = list(self.sources.values())
            now = monotonic()
            for state in sources:
                with state.lock:
                    state.failures = {
                        token: failure for token, failure in state.failures.items() if failure[0] > now
                    }
                    for key, channel in list(state.channels.items()):
                        if channel.ready.is_set() and now - channel.ingest.last_data > STALL_TIMEOUT:
                            error = LiveError(504, "stream_source_stalled", "The live source stopped sending media.")
                            self.drop_channel(state, key, channel, error)
                            continue
                        for output_key, output in list(channel.outputs.items()):
                            if output.process.ready.is_set() and now - output.process.last_data > STALL_TIMEOUT:
                                error = LiveError(504, "stream_output_stalled", "The relay stopped producing media for this player.")
                                self.drop_output(state, channel, output_key, output, error)
                                continue
                            for grant in list(output.grants.values()):
                                if grant.connections:
                                    grant.connections = {item for item in grant.connections if not item.closed}
                                    if not grant.connections:
                                        grant.expires_at = now + RECONNECT_GRACE
                                if not grant.connections and grant.expires_at < now:
                                    self.drop_grant(state, grant)
                        self.prune(state, key, channel)

    def cleanup(self):
        self.shutdown.set()
        with self.lock:
            source_ids = list(self.sources)
        for source_id in source_ids:
            self.delete_source(source_id)


live_relay = LiveRelay()
