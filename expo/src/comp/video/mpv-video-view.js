import React from 'react'
import LibmpvView from '@snowsuite/expo-libmpv'
import Snow from '@snowsuite/expo-snowui'
import CONST from '../../constant'
import { useAppContext } from '../../app-context'

const END_WINDOW_SECONDS = 5

export default function MpvVideoView(props) {
    const {
        sendHubData,
        emitHubEvent,
        useHubState
    } = Snow.useSnowContext(props)
    const appContext = useAppContext()
    const clientOptions = props.clientOptions || appContext?.clientOptions || {}

    const videoUrl = useHubState((state) => state?.videoUrl)
    const isPlaying = useHubState((state) => state?.isPlaying)
    const isVideoViewReady = useHubState((state) => state?.isVideoViewReady)
    const isTranscode = useHubState((state) => state?.isTranscode)
    const isSeekable = useHubState((state) => state?.isSeekable)
    const live = useHubState((state) => state?.live)
    const durationSeconds = useHubState((state) => state?.durationSeconds)
    const seekToSeconds = useHubState((state) => state?.seekToSeconds)
    const videoWidthState = useHubState((state) => state?.videoWidth)
    const videoHeightState = useHubState((state) => state?.videoHeight)
    const playbackPlan = useHubState((state) => state?.playbackPlan)
    const mpvDecodingMode = useHubState((state) => state?.mpvDecodingMode)
    const audioTrackIndex = useHubState((state) => state?.audioTrackIndex)
    const subtitleTrackIndex = useHubState((state) => state?.subtitleTrackIndex)
    const audioDelaySeconds = useHubState((state) => state?.audioDelaySeconds)
    const subtitleDelaySeconds = useHubState((state) => state?.subtitleDelaySeconds)
    const subtitleFontScale = useHubState((state) => state?.subtitleFontScale)
    const subtitleColor = useHubState((state) => state?.subtitleColor)

    const forwardRef = React.useRef(null)
    const firstFrameFiredRef = React.useRef(false)
    const initialPosRef = React.useRef(null)
    const lastAppliedSeekRef = React.useRef(seekToSeconds)
    const atEndRef = React.useRef(false)
    const leavingEndRef = React.useRef(false)

    const isNearEnd = (seconds) => durationSeconds > 0 && seconds >= durationSeconds - END_WINDOW_SECONDS

    React.useEffect(() => {
        firstFrameFiredRef.current = false
        initialPosRef.current = null
        atEndRef.current = false
        leavingEndRef.current = false
        lastAppliedSeekRef.current = seekToSeconds
    }, [videoUrl])

    React.useEffect(() => {
        if (!videoUrl || isVideoViewReady) {
            return
        }
        if (forwardRef.current?.runCommand) {
            if (clientOptions?.audioCompression) {
                forwardRef.current.runCommand('set|af|acompressor=ratio=4,loudnorm').catch(() => { })
            } else {
                forwardRef.current.runCommand('set|del-af|@').catch(() => { })
            }
        }
        emitHubEvent('player.ready')
    }, [videoUrl, isVideoViewReady, clientOptions, emitHubEvent])

    React.useEffect(() => {
        if (!isVideoViewReady || isTranscode || seekToSeconds == null) {
            return
        }
        if (seekToSeconds !== lastAppliedSeekRef.current) {
            lastAppliedSeekRef.current = seekToSeconds
            atEndRef.current = isNearEnd(seekToSeconds)
            // Positions from before the seek can still arrive, ignore them until playback has left the end
            leavingEndRef.current = !atEndRef.current
            if (forwardRef.current?.runCommand) {
                forwardRef.current.runCommand(`seek|${seekToSeconds}|absolute`).catch(() => { })
            }
        }
    }, [seekToSeconds, isVideoViewReady, isTranscode])

    const disableHeavyAss = () => {
        forwardRef.current?.runCommand?.('set|sub-ass-override|force').catch(() => { })
    }

    React.useEffect(() => {
        if (forwardRef.current?.runCommand && isVideoViewReady && subtitleFontScale !== undefined) {
            disableHeavyAss()
            forwardRef.current.runCommand(`set|sub-scale|${subtitleFontScale}`).catch(() => { })
        }
    }, [subtitleFontScale, isVideoViewReady])

    React.useEffect(() => {
        if (forwardRef.current?.runCommand && isVideoViewReady && subtitleColor) {
            disableHeavyAss()
            forwardRef.current.runCommand(`set|sub-color|${subtitleColor.shade}/${subtitleColor.alpha}`).catch(() => { })
        }
    }, [subtitleColor, isVideoViewReady])

    React.useEffect(() => {
        if (audioDelaySeconds !== undefined && forwardRef.current?.runCommand && isVideoViewReady) {
            forwardRef.current.runCommand(`set|audio-delay|${audioDelaySeconds}`).catch(() => { })
        }
    }, [audioDelaySeconds, isVideoViewReady])

    React.useEffect(() => {
        if (subtitleDelaySeconds !== undefined && forwardRef.current?.runCommand && isVideoViewReady) {
            forwardRef.current.runCommand(`set|sub-delay|${subtitleDelaySeconds}`).catch(() => { })
        }
    }, [subtitleDelaySeconds, isVideoViewReady])

    const eventHandler = (rawEvent) => {
        const libmpvEvent = rawEvent?.nativeEvent || rawEvent
        if (!libmpvEvent?.property) {
            return
        }

        if (libmpvEvent.property === 'time-pos') {
            const rawPos = Number(libmpvEvent.value)

            if (!firstFrameFiredRef.current && !isNaN(rawPos)) {
                const targetPos = isTranscode ? 0 : (seekToSeconds || 0)
                if (targetPos > 0 && rawPos < targetPos - 2) {
                    // Waiting on initial seek to settle
                } else if (initialPosRef.current === null) {
                    initialPosRef.current = rawPos
                    if (rawPos > targetPos + 0.1) {
                        firstFrameFiredRef.current = true
                        emitHubEvent('player.firstFrame')
                    }
                } else if (rawPos > initialPosRef.current + 0.03) {
                    firstFrameFiredRef.current = true
                    emitHubEvent('player.firstFrame')
                }
            }

            if (!isSeekable) {
                sendHubData({ isSeekable: true }, 'player.seekable')
            }
            let adjustedSeconds = Math.floor(libmpvEvent.value)
            if (isTranscode) {
                adjustedSeconds += seekToSeconds ?? 0
            }
            const nearEnd = isNearEnd(adjustedSeconds)
            if (!nearEnd) {
                leavingEndRef.current = false
            }
            atEndRef.current = nearEnd && !leavingEndRef.current
            emitHubEvent('player.progress', {
                seconds: adjustedSeconds,
                source: 'player-event'
            })
        } else if (libmpvEvent.property === 'seekable') {
            sendHubData({ isSeekable: true }, 'player.seekable')
        } else if (!['demuxer-cache-time', 'track-list'].includes(libmpvEvent.property)) {
            emitHubEvent('player.log', { kind: 'mpvevent', libmpvEvent })
        }

        // expo-libmpv always reports eof-reached as false, and also sends it while loading and seeking.
        // Only the playback position can tell those apart from the real end of the file.
        const reachedEnd = libmpvEvent.value === true || (!live && firstFrameFiredRef.current && atEndRef.current)
        if (libmpvEvent.property === 'eof-reached' && reachedEnd) {
            emitHubEvent('player.update', {
                kind: 'mpvevent',
                data: {
                    event: 'onEnd'
                }
            })
        }
    }

    const logHandler = (rawLog) => {
        const libmpvLog = rawLog?.nativeEvent || rawLog
        if (libmpvLog?.text && !libmpvLog.text.includes('Description:')) {
            emitHubEvent('player.log', { kind: 'mpvlog', libmpvLog })
        }
    }

    if (!videoUrl) {
        return null
    }

    let resolvedWidth = CONST.resolution.fullHd.width
    let resolvedHeight = CONST.resolution.fullHd.height
    if (clientOptions?.resolutionKind === '2160p') {
        resolvedWidth = CONST.resolution.ultraHd.width
        resolvedHeight = CONST.resolution.ultraHd.height
    }
    if (clientOptions?.resolutionKind === 'Video File') {
        resolvedWidth = videoWidthState
        resolvedHeight = videoHeightState
    }

    let videoOutput = playbackPlan?.mpv_video_output || 'gpu'
    let decodingMode = mpvDecodingMode || playbackPlan?.mpv_decoding_mode || 'mediacodec'
    let acceleratedCodecs = playbackPlan?.mpv_accelerated_codecs || 'h264,hevc,mpeg4,mpeg2video,vp8,vp9,av1'
    let videoSync = playbackPlan?.mpv_video_sync || 'audio'

    const safeUrl = videoUrl.includes('%')
        ? videoUrl
        : encodeURI(videoUrl).replace(/#/g, '%23')

    return (
        <LibmpvView
            ref={forwardRef}
            style={{ flex: 1, width: '100%', height: '100%' }}
            videoOutput={videoOutput}
            decodingMode={decodingMode}
            acceleratedCodecs={acceleratedCodecs}
            videoSync={videoSync}
            playUrl={safeUrl}
            isPlaying={isPlaying}
            surfaceWidth={resolvedWidth}
            surfaceHeight={resolvedHeight}
            onLibmpvEvent={eventHandler}
            onLibmpvLog={logHandler}
            selectedAudioTrack={audioTrackIndex}
            selectedSubtitleTrack={subtitleTrackIndex}
            seekToSeconds={live ? undefined : seekToSeconds}
        />
    )
}
