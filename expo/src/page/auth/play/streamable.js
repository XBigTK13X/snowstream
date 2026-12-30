import PlayMediaPage from './media'

const playbackPayload = (response) => ({
    url: response.url,
    name: response.name,
    durationSeconds: response.duration_seconds,
    mpvDecodingMode: response.stream_source.kind === 'FrigateNvr' ? 'no' : null,
    plan: response.plan,
    tracks: response.tracks,
    info: response.info,
    live: response.live,
    liveGrant: response.live_grant,
    liveLogName: response.live_log_name,
    audio_index: response.audio_index,
    subtitle_index: response.subtitle_index
})

const playbackError = (error) => {
    const detail = error?.err?.response?.data?.detail
    if (detail?.code?.startsWith('stream_')) {
        return { ...detail, terminal: true }
    }
    const status = error?.err?.response?.status
    if (status >= 500 || status === 408 || status === 429) {
        return {
            message: `The server could not start the stream (HTTP ${status}).`,
            terminal: true,
            retryable: [408, 429, 500, 502, 503, 504].includes(status)
        }
    }
    if (['ECONNABORTED', 'ETIMEDOUT', 'ERR_NETWORK'].includes(error?.err?.code)) {
        return { message: 'The connection to the playback server was interrupted.', terminal: true, retryable: true }
    }
    return error
}

export default function PlayStreamablePage() {
    const loadVideo = async (apiClient, routeParams, deviceProfile, playerKind) => {
        try {
            const response = await apiClient.getStreamable(routeParams.streamableId, deviceProfile, playerKind)
            return playbackPayload(response)
        } catch (error) {
            return { error: playbackError(error) }
        }
    }

    const loadTranscode = async (apiClient, routeParams, deviceProfile, progressSeconds, playerKind) => {
        try {
            const streamable = await apiClient.getStreamable(routeParams.streamableId, deviceProfile, playerKind, true)
            const response = await apiClient.createStreamableTranscodeSession({
                streamableId: streamable.id,
                deviceProfile,
                playerKind
            })
            if (response.live) {
                return playbackPayload(response)
            }
            return {
                ...playbackPayload(streamable),
                url: response.transcode_url,
                transcodeId: response.transcode_session_id
            }
        } catch (error) {
            return { error: playbackError(error) }
        }
    }

    return (
        <PlayMediaPage
            loadVideo={loadVideo}
            loadTranscode={loadTranscode}
        />
    )
}
