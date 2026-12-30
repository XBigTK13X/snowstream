const ID = {
    segment: 0x18538067,
    info: 0x1549a966,
    tracks: 0x1654ae6b,
    trackEntry: 0xae,
    trackNumber: 0xd7,
    trackUid: 0x73c5,
    trackType: 0x83,
    timestampScale: 0x2ad7b1,
    cluster: 0x1f43b675,
    timestamp: 0xe7,
    simpleBlock: 0xa3,
    blockGroup: 0xa0,
    block: 0xa1,
    blockDuration: 0x9b
}

const MAX_ELEMENT_BYTES = 16 * 1024 * 1024

export class LiveWebmConnectionError extends Error {}

const join = (parts) => {
    const result = new Uint8Array(parts.reduce((size, part) => size + part.length, 0))
    let offset = 0
    for (const part of parts) {
        result.set(part, offset)
        offset += part.length
    }
    return result
}

const readVint = (bytes, offset, keepMarker = false) => {
    if (offset >= bytes.length) {
        return null
    }
    const width = Math.clz32(bytes[offset]) - 23
    if (width < 1 || width > 8) {
        throw new Error('Invalid live WebM element')
    }
    if (offset + width > bytes.length) {
        return null
    }
    let value = keepMarker ? bytes[offset] : bytes[offset] ^ (128 >> (width - 1))
    let unknown = !keepMarker && value === (128 >> (width - 1)) - 1
    for (let index = 1; index < width; index += 1) {
        const byte = bytes[offset + index]
        value = value * 256 + byte
        unknown = unknown && byte === 255
    }
    return { value, width, unknown }
}

const readElement = (bytes, offset = 0) => {
    const id = readVint(bytes, offset, true)
    const size = id && readVint(bytes, offset + id.width)
    if (!size) {
        return null
    }
    const start = offset + id.width + size.width
    const isSegment = id.value === ID.segment
    if (!isSegment && (size.unknown || size.value > MAX_ELEMENT_BYTES)) {
        throw new Error('Live WebM element is too large')
    }
    const end = isSegment ? start : start + size.value
    if (end > bytes.length) {
        return null
    }
    return { id: id.value, bytes: bytes.subarray(offset, end), data: bytes.subarray(start, end), end }
}

function* elements(bytes) {
    let offset = 0
    while (offset < bytes.length) {
        const element = readElement(bytes, offset)
        if (!element) {
            throw new Error('Incomplete live WebM element')
        }
        yield element
        offset = element.end
    }
}

async function* streamElements(reader) {
    let pending = new Uint8Array()
    while (true) {
        const { value, done } = await reader.read().catch(() => {
            throw new LiveWebmConnectionError('The live stream connection was interrupted.')
        })
        if (done) {
            return
        }
        pending = join([pending, value])
        let offset = 0
        while (offset < pending.length) {
            const element = readElement(pending, offset)
            if (!element) {
                break
            }
            yield element
            offset = element.end
        }
        pending = pending.slice(offset)
    }
}

const integer = (bytes) => bytes.reduce((value, byte) => value * 256 + byte, 0)

const encode = (value, width) => {
    const bytes = new Uint8Array(width)
    for (let offset = width - 1; offset >= 0; offset -= 1) {
        bytes[offset] = value % 256
        value = Math.floor(value / 256)
    }
    return bytes
}

const vint = (value) => {
    const width = Math.max(1, Math.ceil(Math.log2(value + 2) / 7))
    const bytes = encode(value, width)
    bytes[0] |= 128 >> (width - 1)
    return bytes
}

const wrap = (id, data) => {
    const width = Math.ceil((32 - Math.clz32(id)) / 8)
    return join([encode(id, width), vint(data.length), data])
}

const readTracks = (data) => {
    const tracks = { video: [], audio: [], subtitle: [] }
    for (const entry of elements(data)) {
        if (entry.id !== ID.trackEntry) {
            continue
        }
        const fields = Array.from(elements(entry.data))
        const type = integer(fields.find((field) => field.id === ID.trackType).data)
        const kind = { 1: 'video', 2: 'audio', 17: 'subtitle' }[type]
        if (kind) {
            const number = integer(fields.find((field) => field.id === ID.trackNumber).data)
            tracks[kind].push({ number, fields, bytes: entry.bytes })
        }
    }
    return tracks
}

const initSegment = (header, tracks, audio) => {
    const entries = tracks.video.map((track) => track.bytes)
    if (audio) {
        const canonicalAudio = tracks.audio[0]
        const fields = audio.fields.map((field) => {
            if (field.id === ID.trackNumber || field.id === ID.trackUid) {
                return canonicalAudio.fields.find((item) => item.id === field.id)?.bytes ?? field.bytes
            }
            return field.bytes
        })
        entries.push(wrap(ID.trackEntry, join(fields)))
    }
    return join([...header, wrap(ID.tracks, join(entries))])
}

const decodeText = new TextDecoder()

const blockTimestamp = (block, width) => {
    const offset = block.data.byteOffset + width
    return new DataView(block.data.buffer, offset, 2).getInt16(0)
}

const captionFromBlock = (group, block, width, timestamp, scale, origin) => {
    const start = (timestamp + blockTimestamp(block, width)) * scale - origin
    const duration = group.find((item) => item.id === ID.blockDuration)
    const end = start + (duration ? integer(duration.data) * scale : 2)
    const text = decodeText.decode(block.data.subarray(width + 3))
    const lines = text.split('\n')
    const body = lines.length > 2 ? lines.slice(2).join('\n') : text
    return body && end > 0 ? new VTTCue(Math.max(0, start), end, body) : null
}

const splitCluster = (cluster, tracks, audio, scale, origin, captions) => {
    const children = Array.from(elements(cluster.data))
    const timestampElement = children.find((child) => child.id === ID.timestamp)
    const timestamp = integer(timestampElement.data)
    const blocks = []
    for (const child of children) {
        if (child.id !== ID.simpleBlock && child.id !== ID.blockGroup) {
            continue
        }
        const group = child.id === ID.blockGroup ? Array.from(elements(child.data)) : []
        const block = child.id === ID.simpleBlock ? child : group.find((item) => item.id === ID.block)
        const track = readVint(block.data, 0)
        const time = blockTimestamp(block, track.width)
        if (tracks.video.some((video) => video.number === track.value)) {
            blocks.push({ time, bytes: child.bytes })
        } else if (track.value === audio?.number) {
            const data = join([vint(tracks.audio[0].number), block.data.subarray(track.width)])
            const rewritten = wrap(block.id, data)
            const bytes = group.length
                ? wrap(ID.blockGroup, join(group.map((item) => item === block ? rewritten : item.bytes)))
                : rewritten
            blocks.push({ time, bytes })
        } else {
            const index = tracks.subtitle.findIndex((subtitle) => subtitle.number === track.value)
            if (index >= 0) {
                const cue = captionFromBlock(group, block, track.width, timestamp, scale, origin)
                if (cue) {
                    captions[index].addCue(cue)
                }
            }
        }
    }
    blocks.sort((left, right) => left.time - right.time)
    return wrap(ID.cluster, join([timestampElement.bytes, ...blocks.map((block) => block.bytes)]))
}

const afterEvent = (target, event, signal, action) => new Promise((resolve, reject) => {
    const finish = (error) => {
        target.removeEventListener(event, success)
        target.removeEventListener('error', failure)
        signal.removeEventListener('abort', abort)
        error ? reject(error) : resolve()
    }
    const success = () => finish()
    const failure = () => finish(new Error('The browser could not decode the live stream.'))
    const abort = () => finish(signal.reason)
    if (signal.aborted) {
        abort()
        return
    }
    target.addEventListener(event, success)
    target.addEventListener('error', failure)
    signal.addEventListener('abort', abort)
    try {
        action()
    } catch (error) {
        finish(error)
    }
})

export const followLiveWebm = async (video, url, selection, captions, signal) => {
    if (!globalThis.MediaSource) {
        throw new Error('This browser does not support WebM live playback.')
    }
    const source = new MediaSource()
    const sourceUrl = URL.createObjectURL(source)
    let reader
    try {
        await afterEvent(source, 'sourceopen', signal, () => { video.src = sourceUrl })
        const response = await fetch(url, { signal, cache: 'no-store' }).catch(() => {
            throw new LiveWebmConnectionError('The live stream could not be reached.')
        })
        if (!response.ok || !response.body) {
            const failure = await response.json().catch(() => null)
            const message = failure?.detail?.message || 'The live stream could not be opened.'
            throw response.status === 503 ? new LiveWebmConnectionError(message) : new Error(message)
        }
        reader = response.body.getReader()
        const header = []
        let scale = 0.001
        let tracks
        let buffer
        let origin
        let audio
        let initialized = false
        for await (const element of streamElements(reader)) {
            if (element.id === ID.info) {
                const field = Array.from(elements(element.data)).find((item) => item.id === ID.timestampScale)
                scale = field ? integer(field.data) / 1e9 : scale
                header.push(element.bytes)
            } else if (element.id === 0x1a45dfa3 || element.id === ID.segment) {
                header.push(element.bytes)
            } else if (element.id === ID.tracks) {
                tracks = readTracks(element.data)
                const mime = tracks.audio.length ? 'video/webm; codecs="vp9,opus"' : 'video/webm; codecs="vp9"'
                if (!MediaSource.isTypeSupported(mime)) {
                    throw new Error('This browser does not support the live WebM codecs.')
                }
                buffer = source.addSourceBuffer(mime)
            } else if (element.id === ID.cluster && buffer) {
                const nextAudio = tracks.audio[selection.current.audio] ?? tracks.audio[0]
                if (origin === undefined) {
                    const timestamp = Array.from(elements(element.data)).find((child) => child.id === ID.timestamp)
                    origin = integer(timestamp.data) * scale
                    buffer.timestampOffset = -origin
                }
                if (!initialized || audio !== nextAudio) {
                    audio = nextAudio
                    await afterEvent(buffer, 'updateend', signal, () => buffer.appendBuffer(initSegment(header, tracks, audio)))
                    initialized = true
                }
                const cluster = splitCluster(element, tracks, audio, scale, origin, captions)
                await afterEvent(buffer, 'updateend', signal, () => buffer.appendBuffer(cluster))
                if (buffer.buffered.length) {
                    const start = buffer.buffered.start(0)
                    const end = buffer.buffered.end(buffer.buffered.length - 1)
                    if (video.currentTime < start || video.currentTime < end - 20) {
                        video.currentTime = Math.max(start, end - 2)
                    }
                    if (end - start > 35) {
                        await afterEvent(buffer, 'updateend', signal, () => buffer.remove(0, end - 25))
                        for (const track of captions) {
                            for (const cue of Array.from(track.cues ?? [])) {
                                if (cue.endTime < end - 25) {
                                    track.removeCue(cue)
                                }
                            }
                        }
                    }
                }
            }
        }
        throw new LiveWebmConnectionError('The live stream ended.')
    } finally {
        reader?.cancel().catch(() => {})
        URL.revokeObjectURL(sourceUrl)
    }
}
