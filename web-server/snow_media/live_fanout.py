import asyncio
from collections import deque
from threading import Condition


CLUSTER = 0x1F43B675
SEGMENT = 0x18538067
MAX_ELEMENT_BYTES = 16 * 1024 * 1024
MAX_REPLAY_BYTES = 24 * 1024 * 1024
MAX_PENDING_BYTES = 32 * 1024 * 1024


def vint_width(first_byte):
    if not first_byte:
        raise ValueError("Invalid EBML integer")
    return 9 - first_byte.bit_length()


def vint(data, offset, keep_marker=False):
    width = vint_width(data[offset])
    if offset + width > len(data):
        raise ValueError("Incomplete EBML integer")
    value = int.from_bytes(data[offset:offset + width], "big")
    if not keep_marker:
        value ^= 1 << (7 * width)
    return value, width


def elements(data):
    offset = 0
    while offset < len(data):
        element_id, id_width = vint(data, offset, keep_marker=True)
        start = offset + id_width
        size, size_width = vint(data, start)
        start += size_width
        end = start + size
        if end > len(data):
            raise ValueError("Truncated EBML element")
        yield element_id, start, end
        offset = end


def starts_with_keyframe(cluster, video_track=1):
    _, payload, end = next(elements(cluster))
    data = memoryview(cluster)[payload:end]
    for element_id, start, end in elements(data):
        if element_id == 0xA3:
            track, width = vint(data, start)
            if track == video_track:
                return bool(data[start + width + 2] & 0x80)
        if element_id == 0xA0:
            group = data[start:end]
            track = None
            has_reference = False
            for child_id, child_start, _ in elements(group):
                if child_id == 0xA1:
                    track, _ = vint(group, child_start)
                elif child_id == 0xFB:
                    has_reference = True
            if track == video_track:
                return not has_reference
    return False


def read_element_header(reader):
    first_byte = reader.read(1)
    if not first_byte:
        return None
    identifier = first_byte + reader.read(vint_width(first_byte[0]) - 1)
    first_size_byte = reader.read(1)
    if not first_size_byte:
        raise ValueError("Missing EBML element size")
    size_bytes = first_size_byte + reader.read(vint_width(first_size_byte[0]) - 1)
    size, width = vint(size_bytes, 0)
    return int.from_bytes(identifier, "big"), size, size == (1 << (7 * width)) - 1, identifier + size_bytes


def read_live_elements(reader):
    while header := read_element_header(reader):
        element_id, size, unknown_size, raw_header = header
        if element_id == SEGMENT:
            yield element_id, raw_header
            continue
        if unknown_size or size > MAX_ELEMENT_BYTES:
            raise ValueError("Live EBML element exceeds the allowed size")
        data = reader.read(size)
        if len(data) != size:
            raise ValueError("Truncated live EBML element")
        yield element_id, raw_header + data


class Subscription:
    def __init__(self, fanout, loop):
        self.fanout = fanout
        self.loop = loop
        self.updated = asyncio.Event() if loop else None
        self.pending = deque()
        self.pending_bytes = 0
        self.closed = False

    def read(self, timeout=1):
        with self.fanout.condition:
            self.fanout.condition.wait_for(lambda: self.pending or self.closed, timeout)
            return self.take_pending()

    async def read_async(self):
        while True:
            with self.fanout.condition:
                chunk = self.take_pending()
                if chunk is not None:
                    return chunk
                self.updated.clear()
            await self.updated.wait()

    def take_pending(self):
        if self.pending:
            chunk = self.pending.popleft()
            self.pending_bytes -= len(chunk)
            return chunk
        return b"" if self.closed else None

    def wake_async(self):
        if self.loop and not self.loop.is_closed():
            try:
                self.loop.call_soon_threadsafe(self.updated.set)
            except RuntimeError:
                pass

    def close(self):
        with self.fanout.condition:
            self.fanout.subscriptions.discard(self)
            self.pending.clear()
            self.pending_bytes = 0
            self.finish()
            self.fanout.condition.notify_all()

    def finish(self):
        self.closed = True
        self.wake_async()

    def append(self, chunk):
        if self.pending_bytes + len(chunk) > MAX_PENDING_BYTES:
            self.close()
            return
        was_empty = not self.pending
        self.pending.append(chunk)
        self.pending_bytes += len(chunk)
        if was_empty:
            self.wake_async()


class LiveFanout:
    def __init__(self):
        self.condition = Condition()
        self.subscriptions = set()
        self.header = b""
        self.replay = []
        self.replay_bytes = 0
        self.closed = False

    def subscribe(self, loop=None):
        with self.condition:
            if self.closed or not self.replay:
                return None
            subscription = Subscription(self, loop)
            subscription.append(self.header)
            for chunk in self.replay:
                subscription.append(chunk)
            self.subscriptions.add(subscription)
            return subscription

    def publish(self, chunk, keyframe):
        with self.condition:
            if self.closed:
                return
            if keyframe:
                self.replay = []
                self.replay_bytes = 0
            if keyframe or self.replay:
                self.replay.append(chunk)
                self.replay_bytes += len(chunk)
                if self.replay_bytes > MAX_REPLAY_BYTES or len(self.replay) > 120:
                    self.replay = []
                    self.replay_bytes = 0
            for subscription in tuple(self.subscriptions):
                subscription.append(chunk)
            self.condition.notify_all()

    def close(self):
        with self.condition:
            self.closed = True
            self.replay = []
            self.replay_bytes = 0
            for subscription in self.subscriptions:
                subscription.finish()
            self.subscriptions.clear()
            self.condition.notify_all()
