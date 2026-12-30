from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from snow_media.live_fanout import LiveFanout
from snow_media.live_pipeline import LiveError, source_failure
from snow_media.live_relay import LiveRelay


class LiveFanoutTest(unittest.TestCase):
    def test_slow_viewer_does_not_block_live_viewer_or_late_join(self):
        with patch("snow_media.live_fanout.MAX_PENDING_BYTES", 12):
            fanout = LiveFanout()
            fanout.header = b"init"
            fanout.publish(b"key1", keyframe=True)
            slow = fanout.subscribe()
            fast = fanout.subscribe()
            self.assertEqual(fast.read(), b"init")
            self.assertEqual(fast.read(), b"key1")

            for chunk in (b"next", b"key2", b"tail"):
                fanout.publish(chunk, keyframe=chunk == b"key2")
                self.assertEqual(fast.read(), chunk)

            self.assertEqual(slow.read(), b"")
            late = fanout.subscribe()
            self.assertEqual([late.read() for _ in range(3)], [b"init", b"key2", b"tail"])
            fanout.close()
            self.assertEqual(late.read(), b"")


class LiveRelayTest(unittest.TestCase):
    def setUp(self):
        self.relay = LiveRelay()
        self.addCleanup(self.relay.cleanup)
        self.source = SimpleNamespace(id=1, kind="IptvM3u", slots=1)
        self.started = Event()
        self.finish_startup = Event()
        self.addCleanup(self.finish_startup.set)
        self.channel_starts = []

        def start_channel(state, key, channel):
            self.channel_starts.append(key)
            self.started.set()
            self.finish_startup.wait(3)
            channel.streams = [{"index": 0, "codec_type": "video"}]
            channel.info = {"tracks": {"video": [{"format": "avc", "bit_depth": "8"}]}}
            channel.ready.set()

        def start_output(state, key, channel, output_key, output, plan, audio, subtitles, audio_index, subtitle_index):
            output.process.fanout.header = b"init"
            output.process.fanout.publish(b"keyframe", keyframe=True)
            output.process.ready.set()

        channel_patch = patch.object(self.relay, "start_channel", side_effect=start_channel)
        output_patch = patch.object(self.relay, "start_output", side_effect=start_output)
        channel_patch.start()
        output_patch.start()
        self.addCleanup(channel_patch.stop)
        self.addCleanup(output_patch.stop)

    def stream(self, name, streamable_id=1):
        return SimpleNamespace(id=streamable_id, url=f"http://example.test/{name}", stream_source=self.source)

    def test_last_slot_is_reserved_once_and_refresh_ids_join(self):
        with ThreadPoolExecutor(max_workers=3) as pool:
            first = pool.submit(self.relay.begin, self.stream("first"), "Web Browser")
            self.assertTrue(self.started.wait(2))
            self.assertEqual(self.relay.usage(self.source)["active_channel_count"], 1)
            same_channel = pool.submit(self.relay.begin, self.stream("first", 2), "Web Browser")
            blocked = pool.submit(self.relay.begin, self.stream("second"), "Web Browser")
            try:
                with self.assertRaises(LiveError) as failure:
                    blocked.result(timeout=2)
                self.assertEqual(failure.exception.status, 409)
                self.assertEqual(self.channel_starts, ["http://example.test/first"])
            finally:
                self.finish_startup.set()
            original = first.result(timeout=2)
            joining = same_channel.result(timeout=2)
            self.assertIs(original.output, joining.output)
            self.relay.close(original.token)
            self.assertEqual(self.relay.usage(self.source)["active_channel_count"], 1)
            self.relay.close(joining.token)
            self.assertEqual(self.relay.usage(self.source)["active_channel_count"], 0)

    def test_cap_reduction_keeps_viewers_and_blocks_new_channels(self):
        self.finish_startup.set()
        self.relay.update_source(self.source.id, 2)
        first = self.relay.begin(self.stream("first"), "Web Browser")
        second = self.relay.begin(self.stream("second"), "Web Browser")
        self.relay.update_source(self.source.id, 1)
        self.assertEqual(self.relay.usage(self.source)["active_channel_count"], 2)
        self.relay.close(first.token)
        with self.assertRaisesRegex(LiveError, "All streaming slots"):
            self.relay.begin(self.stream("third"), "Web Browser")
        self.relay.close(second.token)
        self.relay.begin(self.stream("third"), "Web Browser")
        self.relay.delete_source(self.source.id)
        self.assertEqual(self.relay.usage(self.source)["active_channel_count"], 0)

    def test_failed_output_keeps_existing_output(self):
        self.finish_startup.set()
        streamable = self.stream("channel")
        browser = self.relay.begin(streamable, "Web Browser")

        def fail_output(state, key, channel, output_key, output, *args):
            output.process.error = source_failure()
            self.relay.output_exited(state, key, channel, output_key, output)

        with patch.object(self.relay, "start_output", side_effect=fail_output):
            with self.assertRaises(LiveError):
                self.relay.begin(streamable, "Google Streamer")
        joined = self.relay.begin(streamable, "Web Browser")
        self.assertIs(browser.output, joined.output)
        self.assertEqual(self.relay.usage(self.source)["active_channel_count"], 1)

    def test_grant_reuses_the_output_during_reconnect(self):
        self.finish_startup.set()
        streamable = self.stream("channel")
        grant = self.relay.begin(streamable, "Web Browser", export_id="playlist-entry")
        same_grant, subscription = self.relay.get_grant(grant.token)
        self.assertIs(grant, same_grant)
        self.assertIsNone(subscription)
        self.assertFalse(grant.connections)

        loop = SimpleNamespace(is_closed=lambda: False, call_soon_threadsafe=lambda callback: callback())
        _, first = self.relay.get_grant(grant.token, loop=loop)
        self.assertEqual(first.read(), b"init")
        self.relay.disconnect(grant, first)
        reconnected, second = self.relay.get_grant(grant.token, loop=loop)
        self.assertIs(reconnected, grant)
        self.assertEqual(second.read(), b"init")
        self.assertEqual(self.relay.usage(self.source)["active_channel_count"], 1)
        self.relay.disconnect(grant, second)

        grant.expires_at = 0
        with self.assertRaisesRegex(LiveError, "expired"):
            self.relay.get_grant(grant.token)

    def test_stream_failure_releases_slot_and_remains_available_to_player(self):
        self.finish_startup.set()
        streamable = self.stream("channel")
        grant = self.relay.begin(streamable, "Web Browser")
        state = self.relay.get_source(self.source.id)
        error = LiveError(504, "stream_source_stalled", "The live source stopped sending media.")
        with state.lock:
            self.relay.drop_channel(state, streamable.url, state.channels[streamable.url], error)
        self.assertEqual(self.relay.usage(self.source)["active_channel_count"], 0)
        with self.assertRaises(LiveError) as failure:
            self.relay.get_grant(grant.token)
        self.assertEqual(failure.exception.detail["code"], "stream_source_stalled")
        self.assertTrue(failure.exception.detail["log_name"].endswith("-ingest.log"))
