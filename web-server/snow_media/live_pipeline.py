from collections import deque
import json
import os
import re
import shlex
import subprocess
from threading import Event, Lock, Thread
from time import monotonic

from snow_media.live_fanout import CLUSTER, LiveFanout, read_live_elements, starts_with_keyframe
from snow_media.transcode_cli import get_dialect
from snow_media.transcode_logs import LiveTranscodeLog


LIVE_KINDS = {"HdHomeRun", "IptvM3u"}
MEDIA_TYPES = {"matroska": "video/x-matroska", "webm": "video/webm"}
START_TIMEOUT = 25
IO_TIMEOUT = 8
TEXT_SUBTITLES = {"ass", "eia_608", "mov_text", "ssa", "subrip", "text", "webvtt"}
MATROSKA_SUBTITLES = TEXT_SUBTITLES | {"dvb_subtitle", "dvd_subtitle", "hdmv_pgs_subtitle"}


class LiveError(Exception):
    def __init__(self, status, code, message, **details):
        self.status = status
        self.detail = {"code": code, "message": message, **details}
        super().__init__(message)


def source_failure():
    return LiveError(502, "stream_source_failed", "The live stream source stopped or could not be opened.")


def unsupported_input():
    return LiveError(422, "stream_input_codec_unsupported", "The server's FFmpeg could not decode a codec used by this live channel.")


def missing_ac4_decoder():
    return LiveError(422, "stream_input_codec_unsupported", "This channel requires an AC-4 decoder in the server's FFmpeg build.")


def ingest_command(url):
    reconnect_options = []
    if url.partition("?")[0].partition("#")[0].lower().endswith(".m3u8"):
        reconnect_options = [
            "-seg_max_retry", "2",
            "-reconnect_on_http_error", "408,429,500,502,503,504",
        ]
    return [
        "ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-loglevel", "info",
        "-rw_timeout", str(IO_TIMEOUT * 1000000),
        "-reconnect", "1", "-reconnect_streamed", "1",
        "-reconnect_on_network_error", "1", "-reconnect_delay_max", "3",
        *reconnect_options,
        "-protocol_whitelist", "http,https,tcp,tls,crypto",
        "-probesize", "5000000", "-analyzeduration", "3000000",
        "-i", url,
        "-map", "0:v:0", "-map", "0:a?", "-map", "0:s?",
        "-map_metadata:g", "-1", "-c:v", "copy", "-c:a", "pcm_s16le", "-c:s", "copy",
        *live_muxer("matroska"),
    ]


def live_muxer(container):
    return [
        "-max_interleave_delta", "500000", "-cluster_time_limit", "500",
        "-cluster_size_limit", "2097152", "-write_crc32", "0", "-live", "1",
        "-flush_packets", "1", "-f", container, "pipe:1",
    ]


def probe_ingest(sample, record=None):
    try:
        probe = subprocess.run(
            [
                "ffprobe", "-v", "error", "-threads", "2", "-show_streams", "-show_frames",
                "-show_entries", "stream:frame_side_data=side_data_type", "-of", "json", "pipe:0",
            ],
            input=sample, capture_output=True, timeout=6, check=True,
        )
        metadata = json.loads(probe.stdout)
        streams = metadata["streams"]
        video = next(track for track in streams if track["codec_type"] == "video")
    except (OSError, ValueError, KeyError, StopIteration, subprocess.SubprocessError) as error:
        if record:
            stderr = getattr(error, "stderr", None)
            record(f"Input probe failed: {type(error).__name__}")
            if stderr:
                record(stderr.decode(errors="replace"))
        raise source_failure() from error

    video_format = {"h264": "avc", "h265": "hevc"}.get(video["codec_name"], video["codec_name"])
    video_track = {
        "format": video_format,
        "bit_depth": video.get("bits_per_raw_sample") or ("10" if "10" in video.get("pix_fmt", "") else "8"),
        "resolution_width": video.get("width"),
        "resolution_height": video.get("height"),
    }
    if video.get("color_transfer") in {"smpte2084", "arib-std-b67"}:
        video_track["hdr_format"] = "HLG" if video["color_transfer"] == "arib-std-b67" else "HDR10"
    side_data_types = {
        entry.get("side_data_type", "")
        for item in [video, *metadata.get("frames", [])]
        for entry in item.get("side_data_list", [])
    }
    if any("DOVI" in kind or "Dolby Vision" in kind for kind in side_data_types):
        video_track["hdr_format"] = "Dolby Vision"
    if any("HDR10+" in kind for kind in side_data_types):
        video_track["hdr_compatibility"] = "HDR10+"
    if any("A53" in kind for kind in side_data_types):
        video["closed_captions"] = 1

    return streams, {"tracks": {"video": [video_track]}}


def output_details(streams, info, plan, audio_index, subtitle_index):
    if plan.transcode_container not in MEDIA_TYPES:
        raise LiveError(422, "stream_output_unsupported", "The device profile has an unsupported live container.")

    audio = [track for track in streams if track["codec_type"] == "audio"]
    subtitle_codecs = TEXT_SUBTITLES if plan.transcode_container == "webm" else MATROSKA_SUBTITLES
    subtitles = [
        track for track in streams
        if track["codec_type"] == "subtitle" and track.get("codec_name") in subtitle_codecs
    ]
    video = next(track for track in streams if track["codec_type"] == "video")
    if video.get("closed_captions"):
        subtitles.append({
            "index": None, "codec_name": "eia_608",
            "tags": {"title": "Closed captions"},
        })

    default_audio = next((index for index, track in enumerate(audio) if track["disposition"]["default"]), 0)
    if audio_index is not None and not -1 <= audio_index < len(audio):
        raise LiveError(422, "stream_track_unavailable", "The requested audio track is unavailable.")
    if subtitle_index is not None and not -1 <= subtitle_index < len(subtitles):
        raise LiveError(422, "stream_track_unavailable", "The requested subtitle track is unavailable.")
    if audio_index is None:
        audio_index = default_audio if audio else -1
    if subtitle_index is None:
        subtitle_index = -1
    tracks = {
        "video": info["tracks"]["video"],
        "audio": [track_details(track, "audio", index, plan.transcode_audio_codec) for index, track in enumerate(audio)],
        "subtitle": [
            track_details(track, "subtitle", index, subtitle_codec(track, plan.transcode_container))
            for index, track in enumerate(subtitles)
        ],
    }
    return audio, subtitles, audio_index, subtitle_index, tracks


def subtitle_codec(track, container):
    if container == "webm":
        return "webvtt"
    return "srt" if track["codec_name"] in TEXT_SUBTITLES else "copy"


def track_details(track, kind, index, codec):
    tags = {key.lower(): value for key, value in track.get("tags", {}).items()}
    if codec == "copy":
        codec = track["codec_name"]
    return {
        "kind": kind,
        f"{kind}_index": index,
        "language": tags.get("language", ""),
        "title": tags.get("title", ""),
        "codec": codec,
        "format": codec,
        "channel_count": track.get("channels", 0),
        "bit_rate": int(track.get("bit_rate", 0)),
        "score": 1,
    }


def output_command(plan, audio, subtitles, audio_index, subtitle_index, caption_fd):
    dialect = get_dialect(plan.video_filter_kind)
    video = dialect.encode(plan.transcode_video_codec)
    audio_codec = dialect.encode(plan.transcode_audio_codec) if audio else None
    if not video or (audio and not audio_codec):
        raise LiveError(422, "stream_output_unsupported", "The configured FFmpeg dialect cannot encode this device profile.")

    command = ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-loglevel", "info"]
    command += shlex.split(dialect.before_input() or "")
    command += ["-thread_queue_size", "256", "-analyzeduration", "1000000", "-i", "pipe:0"]
    if caption_fd is not None:
        command += [
            "-thread_queue_size", "256", "-analyzeduration", "1000000", "-f", "lavfi", "-i",
            f"movie=filename=/proc/self/fd/{caption_fd}:format_name=matroska:streams=v[out0+subcc]",
        ]

    command += ["-map", "0:v:0", *shlex.split(video)]
    filters = [item for item in (dialect.before_encode_filter(), dialect.after_encode_filter()) if item] if plan.video_filter_kind else []
    if filters:
        command += ["-vf", ",".join(filters)]
    if plan.video_filter_kind:
        command += shlex.split(dialect.after_encode_parameters() or "")
    if plan.transcode_bit_rate:
        command += ["-b:v", plan.transcode_bit_rate]
    if "libx265" in command:
        command += ["-preset", "ultrafast", "-tune", "zerolatency", "-forced-idr", "1"]
        if "-x265-params" not in command:
            command += ["-x265-params", "pools=4:log-level=error"]
    if "libvpx-vp9" in command:
        command += ["-deadline", "realtime", "-cpu-used", "6", "-row-mt", "1", "-lag-in-frames", "0"]
    command += ["-force_key_frames", "expr:gte(t,n_forced*2)"]

    if audio:
        command += shlex.split(audio_codec)
        for index, track in enumerate(audio):
            command += ["-map", f"0:{track['index']}", f"-disposition:a:{index}", "default" if index == audio_index else "0"]
            if plan.transcode_audio_codec == "opus" and track.get("channels", 0) > 2:
                command += [f"-mapping_family:a:{index}", "1"]

    for index, track in enumerate(subtitles):
        selection = "1:s:0" if track["index"] is None else f"0:{track['index']}"
        command += [
            "-map", selection, f"-c:s:{index}", subtitle_codec(track, plan.transcode_container),
            f"-disposition:s:{index}", "default" if index == subtitle_index else "0",
        ]
        if track["index"] is None:
            command += [f"-metadata:s:s:{index}", "title=Closed captions"]

    return command + live_muxer(plan.transcode_container)


class LiveProcess:
    def __init__(self, source_kind=None, log_name=None):
        self.fanout = LiveFanout()
        self.ready = Event()
        self.lock = Lock()
        self.process = None
        self.stopped = Event()
        self.error = None
        self.input_error = None
        self.source_kind = source_kind
        self.last_data = monotonic()
        self.diagnostics = deque(maxlen=40)
        self.on_exit = None
        self.log_name = log_name
        self.live_log = None

    def open_log(self):
        with self.lock:
            if self.log_name and not self.live_log and not self.stopped.is_set():
                self.live_log = LiveTranscodeLog(self.log_name)

    def record(self, message):
        if self.live_log:
            self.live_log.write(message)

    def close_log(self):
        if self.live_log:
            self.live_log.close()

    def annotate(self, error):
        if self.log_name:
            error.detail.setdefault("log_name", self.log_name)
        return error

    def start(self, command, on_exit, feed=None, captions=None):
        self.open_log()
        try:
            caption_fd, caption_writer, caption_feed = captions or (None, None, None)
            with self.lock:
                if self.stopped.is_set():
                    self.close_log()
                    return
                self.on_exit = on_exit
                display_command = [
                    "[upstream URL]" if part.startswith(("http://", "https://")) else part
                    for part in command
                ]
                self.record("Starting FFmpeg: " + shlex.join(display_command))
                self.process = subprocess.Popen(
                    command, stdin=subprocess.PIPE if feed else subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=65536,
                    pass_fds=(caption_fd,) if captions else (),
                )
                process = self.process
        except OSError as error:
            self.record(f"Could not start FFmpeg: {error}")
            self.stop(source_failure() if self.source_kind else self.output_failure())
            on_exit()
            self.close_log()
            return
        finally:
            if captions:
                os.close(caption_fd)
                if not self.process:
                    os.close(caption_writer)
                    caption_feed.close()
            if not self.process and feed:
                feed.close()
        if feed:
            Thread(target=self.write_input, args=(feed, process.stdin), daemon=True).start()
        if captions:
            Thread(target=self.write_input, args=(caption_feed, os.fdopen(caption_writer, "wb")), daemon=True).start()
        diagnostics = Thread(target=self.read_diagnostics, daemon=True)
        diagnostics.start()
        Thread(target=self.read_output, args=(diagnostics,), daemon=True).start()

    def write_input(self, feed, writer):
        try:
            with writer:
                while not self.stopped.is_set():
                    chunk = feed.read()
                    if chunk is None:
                        continue
                    if not chunk:
                        break
                    writer.write(chunk)
                    writer.flush()
        except OSError:
            pass
        finally:
            feed.close()

    def read_diagnostics(self):
        with self.process.stderr:
            for line in iter(lambda: self.process.stderr.readline(8192), b""):
                message = line.decode(errors="replace")
                self.record(message)
                text = message.lower()
                self.diagnostics.append(text)
                if self.source_kind and (
                    any(codec in text for codec in ("ac-4", "ac4", "0x00ac", "[172]"))
                    and any(failure in text for failure in ("no decoder", "decoder not found", "unknown decoder", "unknown codec"))
                ):
                    self.input_error = missing_ac4_decoder()

    def read_output(self, diagnostics):
        try:
            with self.process.stdout:
                for element_id, chunk in read_live_elements(self.process.stdout):
                    if self.stopped.is_set():
                        return
                    if element_id != CLUSTER:
                        if not self.ready.is_set():
                            if len(self.fanout.header) + len(chunk) > 16 * 1024 * 1024:
                                raise ValueError("Live EBML header exceeds the allowed size")
                            self.fanout.header += chunk
                        continue
                    self.last_data = monotonic()
                    keyframe = starts_with_keyframe(chunk)
                    self.fanout.publish(chunk, keyframe)
                    if keyframe and not self.ready.is_set():
                        self.record("First decodable cluster is ready")
                        self.ready.set()
        except (OSError, ValueError, IndexError) as error:
            if not self.stopped.is_set():
                self.record(f"Unable to read FFmpeg output: {error}")
        finally:
            if not self.stopped.is_set():
                if self.process.poll() is None:
                    try:
                        self.process.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        self.kill()
                diagnostics.join(timeout=1)
                self.stop(self.failure(), "FFmpeg output ended")
                self.on_exit()
            return_code = self.process.wait()
            diagnostics.join(timeout=1)
            self.record(f"FFmpeg exited with status {return_code}")
            self.close_log()

    def output_failure(self):
        return LiveError(502, "stream_output_failed", "The server could not produce the live stream for this device profile.")

    def failure(self):
        diagnostics = "".join(self.diagnostics.copy())
        if self.input_error:
            return self.input_error
        if self.source_kind == "HdHomeRun" and re.search(r"http[^\n]*\b503\b", diagnostics):
            return LiveError(503, "stream_source_upstream_busy", "HDHomeRun could not tune this channel (HTTP 503).")
        if self.source_kind and self.ready.is_set() and "timed out" in diagnostics:
            return LiveError(504, "stream_source_stalled", "The live source stopped sending media.")
        if not self.source_kind and any(message in diagnostics for message in ("unknown encoder", "encoder not found")):
            return LiveError(422, "stream_output_unsupported", "The server's FFmpeg is missing an encoder for this device profile.")
        if any(message in diagnostics for message in ("decoder not found", "unknown decoder", "decoding requested, but no decoder")):
            return unsupported_input()
        return source_failure() if self.source_kind else self.output_failure()

    def kill(self):
        try:
            self.process.kill()
        except ProcessLookupError:
            pass

    def stop(self, error=None, reason=None):
        with self.lock:
            if self.stopped.is_set():
                return
            if error:
                self.error = self.annotate(error)
            detail = f" ({error.detail['code']}: {error})" if error else ""
            stop_reason = reason or ("Relay failed" if error else "No remaining viewers")
            self.record(f"Stopping relay process: {stop_reason}{detail}")
            self.stopped.set()
            if self.process and self.process.poll() is None:
                self.kill()
            self.fanout.close()
            self.ready.set()
