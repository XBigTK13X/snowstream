import React from 'react'
import Snow from '@snowsuite/expo-snowui'
import util from '../util'
import { config } from '../settings'
import { useAppContext } from '../app-context'
import { initialPlayerHubState, resolvePlaybackConfig } from './player-hub'

const MAX_LOGS = 300
const LIVE_STATUS_DELAY_MS = 6000
const LIVE_START_TIMEOUT_MS = 25000
const LIVE_STALL_TIMEOUT_MS = 14000
const LIVE_RECOVERY_RESET_SECONDS = 45
const LIVE_RECOVERY_DELAYS_MS = [750, 2000, 4000]
const LIVE_RECOVERABLE_ERRORS = new Set([
    'stream_source_failed',
    'stream_source_stalled',
    'stream_source_start_timeout',
    'stream_source_upstream_busy',
    'stream_output_failed',
    'stream_output_stalled',
    'stream_output_start_timeout',
    'stream_grant_expired',
    'stream_reconnect_pending'
])

const canRecoverLive = (error) => error?.code
    ? LIVE_RECOVERABLE_ERRORS.has(error.code)
    : !!error?.retryable || !error?.terminal

const restoreTrack = (tracks, kind, selected, defaultIndex) => {
    if (selected === -1 || tracks?.some((track) => track[`${kind}_index`] === selected)) {
        return selected
    }
    return defaultIndex
}

export function usePlayerActions() {
    const {
        apiClient,
        clientOptions,
        routes
    } = useAppContext()

    const {
        navPush,
        navPop,
        navReset,
        clearModals,
        closeOverlay,
        currentRoute,
        getHubState,
        sendHubData,
        resetHub
    } = Snow.useSnowContext()

    const routeParams = currentRoute?.routeParams || {}
    const handlersRef = React.useRef({})
    const logsRef = React.useRef([])
    const activeSessionRef = React.useRef(0)
    const completingSessionRef = React.useRef(null)
    const closingLiveRef = React.useRef(Promise.resolve())
    const playbackSettledRef = React.useRef(false)
    const targetSeekRef = React.useRef(0)
    const latestProgressRef = React.useRef(null)
    const liveProgressRef = React.useRef(null)
    const liveStatusRequestRef = React.useRef(null)
    const liveRecoveryRef = React.useRef(null)
    const loadRequestRef = React.useRef(null)

    const setHandlers = (nextHandlers) => {
        handlersRef.current = nextHandlers
    }

    const hasHandlers = () => {
        return !!(handlersRef.current.loadVideo || handlersRef.current.loadTranscode)
    }

    const closeActiveTranscode = (transcodeId) => {
        if (transcodeId && apiClient) {
            apiClient.closeTranscodeSession(transcodeId)
        }
    }

    const closeLivePlayback = (grant, error) => {
        if (grant && apiClient) {
            closingLiveRef.current = Promise.allSettled([
                closingLiveRef.current,
                Promise.resolve(error && apiClient.reportLiveStreamFailure(grant, error.message, error.player))
                    .then(() => apiClient.closeLiveStream(grant))
            ])
        }
    }

    const addLog = (logEvent) => {
        const logPlayback = clientOptions?.logPlayback || routeParams?.logPlayback
        if (!logPlayback) {
            return
        }

        const serialized = Snow.stringifySafe(logEvent)
        logsRef.current.push(serialized)
        if (logsRef.current.length > MAX_LOGS) {
            logsRef.current.shift()
        }
        getHubState().logs = logsRef.current
    }

    const savePlaybackLogs = () => {
        if (!apiClient) {
            return Promise.resolve()
        }
        return apiClient.savePlaybackLogs(logsRef.current)
    }

    const onCriticalError = (error, sessionId) => {
        if (sessionId !== undefined && sessionId !== activeSessionRef.current) {
            return
        }

        playbackSettledRef.current = false
        const currentState = getHubState()
        if (currentState.playbackFailed) {
            return
        }

        if (!currentState.live && !error?.terminal && !currentState.isTranscode && navPush) {
            const nextParams = { ...routeParams, transcode: true }
            const nextMessages = [...(currentState.statusMessages || []), 'Direct play failed, switching to transcode...']
            sendHubData({
                videoLoaded: false,
                videoLoading: true,
                videoUrl: null,
                videoFile: null,
                isTranscode: true,
                statusMessages: nextMessages
            }, 'player.fallbackTranscode')
            navPush({ params: nextParams, func: false })
            return
        }

        const failure = currentState.live ? {
            message: error?.message || 'Unable to play the live stream.',
            log_name: currentState.liveLogName,
            ...error
        } : error
        closeLivePlayback(currentState.liveGrant, currentState.live ? {
            message: failure.message, player: currentState.playerKind
        } : null)
        sendHubData({
            ...(currentState.live ? { videoUrl: null, liveGrant: null, isPlaying: false } : {}),
            playbackFailed: failure,
            videoLoading: false,
            playbackSettled: false
        }, 'player.failed')
    }

    const parseVideoPayload = async (response, sessionId, recovering = false) => {
        if (sessionId !== activeSessionRef.current) {
            closeLivePlayback(response?.liveGrant)
            return
        }

        addLog({
            kind: 'snowstream',
            message: 'video loaded',
            parseVideoPayload: response.live ? { name: response.name, plan: response.plan } : response
        })

        if (response.error) {
            return onCriticalError(response.error, sessionId)
        }

        const currentState = getHubState()
        let targetUrl = response.url

        if (targetUrl && !response.live) {
            const exists = await util.urlExists(targetUrl, currentState.isTranscode)
            if (sessionId !== activeSessionRef.current) {
                return
            }
            if (!exists) {
                targetUrl = targetUrl.replace(
                    /^([^:]+:\/\/[^/]+)(\/.*)?$/,
                    (full, base, rest) =>
                        base + (rest ? '/' + rest.slice(1).split('/').map(encodeURIComponent).join('/') : '')
                )
            }
        }

        let videoFile = response.live ? response.name : targetUrl
        if (videoFile.includes('/')) {
            videoFile = videoFile.split('/').at(-1)
        }

        const nextMessages = [...(currentState.statusMessages || []), 'Stream info loaded']
        nextMessages.push(videoFile)
        if (currentState.seekToSeconds > 0) {
            nextMessages.push(`Resuming from ${util.secondsToTimestamp(currentState.seekToSeconds)}`)
        }

        const playerKind = response.live && currentState.playerKind === 'mpv' && response.plan?.player === 'exo'
            ? 'exo'
            : currentState.playerKind
        if (response.live) {
            liveProgressRef.current = { at: Date.now(), position: null, firstPosition: null }
        }
        const patch = {
            ...(response.live ? {
                live: true,
                liveGrant: response.liveGrant,
                liveLogName: response.liveLogName,
                isTranscode: true,
                isSeekable: false,
                seekToSeconds: 0,
                progressSeconds: 0,
                playerKind
            } : {}),
            videoUrl: targetUrl,
            videoFile: videoFile,
            videoLoaded: true,
            videoLoading: false,
            isPlaying: playerKind !== 'web' && !currentState.controlsVisible && !currentState.zoomEditing,
            videoTitle: response.name || '',
            durationSeconds: response.durationSeconds || 0,
            mediaTracks: response.tracks || null,
            playbackPlan: response.plan || {},
            mpvDecodingMode: response.mpvDecodingMode || null,
            audioTrackIndex: recovering
                ? restoreTrack(response.tracks?.audio, 'audio', currentState.audioTrackIndex, response.audio_index)
                : response.audio_index ?? currentState.audioTrackIndex,
            subtitleTrackIndex: recovering
                ? restoreTrack(response.tracks?.subtitle, 'subtitle', currentState.subtitleTrackIndex, response.subtitle_index)
                : response.subtitle_index ?? currentState.subtitleTrackIndex,
            statusMessages: nextMessages
        }

        if (response.tracks?.video) {
            patch.videoWidth = response.tracks.video[0]?.resolution_width
            patch.videoHeight = response.tracks.video[0]?.resolution_height
        }

        if (response.transcodeId) {
            if (currentState.transcodeId && currentState.transcodeId !== response.transcodeId) {
                closeActiveTranscode(currentState.transcodeId)
            }
            patch.transcodeId = response.transcodeId
        }

        sendHubData(patch, 'player.videoLoaded')
    }

    const loadVideo = () => {
        activeSessionRef.current += 1
        const currentSession = activeSessionRef.current

        const playbackConfig = resolvePlaybackConfig(routeParams, clientOptions)
        const isTranscode = playbackConfig.isTranscode
        const playerKind = playbackConfig.playerKind
        const initialSeekSeconds = playbackConfig.seekToSeconds || 0

        targetSeekRef.current = initialSeekSeconds
        playbackSettledRef.current = false
        latestProgressRef.current = null
        liveRecoveryRef.current = { attempts: 0, running: false }
        liveProgressRef.current = null
        loadRequestRef.current = null

        const loadHandler = isTranscode
            ? handlersRef.current.loadTranscode
            : handlersRef.current.loadVideo

        if (!apiClient || !loadHandler) {
            return
        }

        addLog({ kind: 'snowstream', 'message': "loadVideo route params", routeParams })

        const initialStatus = isTranscode
            ? 'Requesting transcode stream'
            : 'Requesting direct stream'

        sendHubData({
            ...initialPlayerHubState,
            ...playbackConfig,
            sessionId: currentSession,
            progressSeconds: initialSeekSeconds,
            videoLoading: true,
            playbackSettled: false,
            statusMessages: [...(initialPlayerHubState.statusMessages || []), initialStatus]
        }, 'player.loading')

        const args = isTranscode
            ? [apiClient, routeParams, clientOptions?.deviceProfile, initialSeekSeconds, playerKind]
            : [apiClient, routeParams, clientOptions?.deviceProfile, playerKind]

        const request = () => loadHandler(...args)
        loadRequestRef.current = request
        closingLiveRef.current.then(() => {
            if (currentSession === activeSessionRef.current) {
                return request().then((response) => parseVideoPayload(response, currentSession))
            }
        }).catch((error) => onCriticalError(error, currentSession))
    }

    const onPauseVideo = () => {
        sendHubData({ controlsVisible: true, isPlaying: false }, 'player.paused')
    }

    const onResumeVideo = () => {
        Snow.hideSystemUi()
        const currentState = getHubState()
        const resume = { controlsVisible: false, zoomEditing: false, isPlaying: true }
        if (currentState.live && currentState.videoUrl && !currentState.isPlaying) {
            const streamUrl = new URL(currentState.videoUrl)
            const resumeCount = Number(streamUrl.searchParams.get('resume')) + 1
            streamUrl.searchParams.set('resume', String(resumeCount))
            playbackSettledRef.current = false
            liveProgressRef.current = { at: Date.now(), position: null, firstPosition: null }
            sendHubData({
                ...resume,
                videoUrl: streamUrl.toString(),
                isVideoViewReady: false,
                playbackSettled: false,
                statusMessages: ['Returning to live']
            }, 'player.liveResumed')
            return
        }
        sendHubData(resume, 'player.resumed')

        if (currentState.completeOnResume) {
            return onPlaybackComplete()
        }
        if (!currentState.live && currentState.transcodeOnResume) {
            onTranscodeSeek()
        }
    }

    const onTranscodeSeek = () => {
        const currentState = getHubState()
        const currentSession = activeSessionRef.current
        const seekTarget = currentState.manualSeekSeconds || 0

        targetSeekRef.current = seekTarget
        playbackSettledRef.current = false
        latestProgressRef.current = null

        addLog({ kind: 'snowstream', message: `transcode triggered seek to ${seekTarget}s` })

        sendHubData({
            videoLoaded: false,
            videoLoading: true,
            videoUrl: null,
            videoFile: null,
            transcodeOnResume: false,
            seekToSeconds: seekTarget,
            playbackSettled: false,
            statusMessages: [...(currentState.statusMessages || []), `Seeking transcode to ${util.secondsToTimestamp(seekTarget)}`]
        }, 'player.transcodeSeeking')

        if (handlersRef.current.loadTranscode && apiClient) {
            handlersRef.current.loadTranscode(
                apiClient,
                routeParams,
                clientOptions?.deviceProfile,
                seekTarget,
                currentState.playerKind
            ).then((response) => parseVideoPayload(response, currentSession))
        }
    }

    const onProgress = async (nextProgressSeconds, source, nextProgressPercent) => {
        const currentState = getHubState()
        const currentSession = activeSessionRef.current
        if (currentState.live) {
            if (currentState.videoUrl && source === 'player-event' && Number.isFinite(nextProgressSeconds)) {
                const progress = liveProgressRef.current
                if (!progress || progress.position !== nextProgressSeconds) {
                    const firstPosition = progress?.firstPosition ?? nextProgressSeconds
                    liveProgressRef.current = { at: Date.now(), position: nextProgressSeconds, firstPosition }
                    if (nextProgressSeconds - firstPosition >= LIVE_RECOVERY_RESET_SECONDS && liveRecoveryRef.current) {
                        liveRecoveryRef.current.attempts = 0
                    }
                }
            }
            return
        }
        let resolvedSeconds = nextProgressSeconds

        if (source === 'manual-seek') {
            if (resolvedSeconds == null && nextProgressPercent != null && currentState.durationSeconds != null) {
                resolvedSeconds = nextProgressPercent * currentState.durationSeconds
            }
            if (resolvedSeconds < 0) {
                resolvedSeconds = 0
            }
            if (currentState.durationSeconds && resolvedSeconds > currentState.durationSeconds) {
                resolvedSeconds = currentState.durationSeconds
            }
            targetSeekRef.current = resolvedSeconds
            playbackSettledRef.current = true
        }

        if (source === 'player-event') {
            if (!Number.isFinite(resolvedSeconds) || completingSessionRef.current === currentSession) {
                return
            }
            if (!playbackSettledRef.current) {
                if (targetSeekRef.current > 0 && resolvedSeconds < targetSeekRef.current - 3) {
                    return
                }
                playbackSettledRef.current = true
            }
        }

        if (source === 'player-event' || source === 'manual-seek') {
            latestProgressRef.current = resolvedSeconds
        }

        const isTerminalEvent = source === 'playback-complete' || source === 'manual-seek'
        const enoughDiff = !currentState.progressSeconds ||
            Math.abs(resolvedSeconds - currentState.progressSeconds) >= config.progressMinDeltaSeconds

        if (!isTerminalEvent && !enoughDiff) {
            return
        }

        const patch = { videoLoaded: true, progressSeconds: resolvedSeconds }

        if (source === 'manual-seek') {
            patch.manualSeekSeconds = resolvedSeconds
            patch.completeOnResume = nextProgressPercent >= 1.0
            patch.playbackSettled = true
            patch.statusMessages = []
            if (!currentState.isTranscode) {
                patch.seekToSeconds = resolvedSeconds
            }
            if (currentState.isTranscode && handlersRef.current.loadTranscode) {
                patch.transcodeOnResume = true
            }
        }

        if (playbackSettledRef.current && currentState.durationSeconds > 0 && resolvedSeconds > 0 && handlersRef.current.updateProgress && apiClient) {
            const isWatched = await handlersRef.current.updateProgress(
                apiClient,
                routeParams,
                resolvedSeconds,
                currentState.durationSeconds
            )

            if (currentSession === activeSessionRef.current) {
                if (isWatched && !currentState.countedWatch && handlersRef.current.increaseWatchCount) {
                    patch.countedWatch = true
                    await handlersRef.current.increaseWatchCount(apiClient, routeParams)
                }
            }
        }

        if (currentSession === activeSessionRef.current) {
            sendHubData(patch, 'player.progressUpdated')
        }
    }

    const onPlaybackComplete = async () => {
        const currentState = getHubState()
        const currentSession = activeSessionRef.current

        if (currentState.live) {
            return checkLivePlayback({ message: 'The live stream ended.' })
        }
        if (currentState.playbackFailed || !playbackSettledRef.current || completingSessionRef.current === currentSession) {
            return
        }

        const currentProgress = latestProgressRef.current ?? currentState.progressSeconds ?? 0
        if (currentState.durationSeconds > 0) {
            const completionThreshold = Math.floor(currentState.durationSeconds * 0.85)
            if (currentProgress < completionThreshold) {
                return
            }
        }

        completingSessionRef.current = currentSession
        const finalDuration = currentState.durationSeconds || currentProgress
        await onProgress(finalDuration, 'playback-complete', 1.0).catch((error) => {
            addLog({ kind: 'snowstream', message: 'Unable to save completed playback progress', error })
        })
        if (currentSession !== activeSessionRef.current) {
            return
        }

        if (handlersRef.current.onComplete && apiClient) {
            return handlersRef.current.onComplete(apiClient, routes, navPush)
        }

        if (navPop) {
            await navPop()
            handlersRef.current = {}
            resetPlayer()
        }
    }

    const onStopVideo = async (goHome = false) => {
        const currentState = getHubState()
        activeSessionRef.current += 1

        const shouldSyncProgress = playbackSettledRef.current &&
            !currentState.playbackFailed &&
            currentState.progressSeconds &&
            handlersRef.current.updateProgress &&
            apiClient

        if (currentState.transcodeId) {
            closeActiveTranscode(currentState.transcodeId)
            sendHubData({ transcodeId: null }, 'player.transcodeClosed')
        }

        if (shouldSyncProgress) {
            await handlersRef.current.updateProgress(
                apiClient,
                routeParams,
                currentState.progressSeconds,
                currentState.durationSeconds || 0
            )
        }

        playbackSettledRef.current = false
        sendHubData({ controlsVisible: false, isPlaying: false }, 'player.stopped')
        clearModals?.()
        closeOverlay?.()

        const customStopHandler = handlersRef.current.onStopVideo
        handlersRef.current = {}
        resetPlayer()

        if (customStopHandler && apiClient) {
            return customStopHandler(apiClient, routes, navPush, navPop, goHome)
        }

        if (goHome && navReset) {
            navPop?.()
            navReset()
            return
        }

        navPop?.()
    }

    const onVideoReady = () => {
        addLog({ kind: 'snowstream', message: 'low level video player reports that it is ready to play' })
        const currentState = getHubState()
        if (!currentState.videoUrl) {
            return
        }
        const readyStatus = currentState.seekToSeconds > 0
            ? `Seeking to ${util.secondsToTimestamp(currentState.seekToSeconds)}`
            : 'Buffering frames'
        const nextMessages = [...(currentState.statusMessages || []), 'Player engine ready', readyStatus]
        sendHubData({
            isVideoViewReady: true,
            isPlaying: !currentState.live || (!currentState.controlsVisible && !currentState.zoomEditing),
            statusMessages: nextMessages
        }, 'player.viewReady')
    }

    const onVideoUpdate = (eventInfo) => {
        const current = getHubState()
        if (!current.videoUrl || (!current.videoLoading && !current.isPlaying && !current.isVideoViewReady)) {
            return
        }

        if ((eventInfo?.kind === 'exoevent' || eventInfo?.kind === 'mpvevent') && eventInfo?.data) {
            if (eventInfo?.data?.data?.currentTime !== undefined) {
                if (current.live) {
                    return
                }
                if (!current.isSeekable) {
                    sendHubData({ isSeekable: true }, 'player.seekable')
                }
                let adjustedSeconds = eventInfo.data.data.currentTime
                if (current.isTranscode) {
                    adjustedSeconds += Number(routeParams?.seekToSeconds ?? 0)
                }
                onProgress(adjustedSeconds, 'player-event')
            } else {
                addLog(eventInfo)
            }
            if (eventInfo?.data?.event === 'onEnd') {
                return onPlaybackComplete()
            }
        }
    }

    const recoverLivePlayback = async (initialError, session, reuseConnection) => {
        const current = getHubState()
        const recovery = liveRecoveryRef.current
        const request = loadRequestRef.current
        if (recovery?.running || current.playbackFailed || session !== activeSessionRef.current) {
            return
        }
        if (!request || !recovery || recovery.attempts >= LIVE_RECOVERY_DELAYS_MS.length || !canRecoverLive(initialError)) {
            return onCriticalError(initialError, session)
        }

        recovery.running = true
        playbackSettledRef.current = false
        liveProgressRef.current = null
        let error = initialError
        try {
            apiClient.reportLiveStreamFailure(current.liveGrant, error.message, current.playerKind)
            sendHubData({
                videoUrl: null,
                videoLoading: true,
                videoLoaded: false,
                isVideoViewReady: false,
                isPlaying: false,
                playbackSettled: false,
                statusMessages: ['Reconnecting to the live stream']
            }, 'player.liveReconnecting')

            while (recovery.attempts < LIVE_RECOVERY_DELAYS_MS.length && canRecoverLive(error)) {
                const delay = LIVE_RECOVERY_DELAYS_MS[recovery.attempts]
                recovery.attempts += 1
                await new Promise((resolve) => setTimeout(resolve, delay))
                if (session !== activeSessionRef.current) {
                    return
                }

                if (reuseConnection && recovery.attempts === 1) {
                    const latest = getHubState()
                    liveProgressRef.current = { at: Date.now(), position: null, firstPosition: null }
                    sendHubData({
                        videoUrl: current.videoUrl,
                        videoLoading: false,
                        videoLoaded: true,
                        isPlaying: current.playerKind !== 'web' && !latest.controlsVisible && !latest.zoomEditing
                    }, 'player.liveReattached')
                    return
                }

                let response
                try {
                    response = await request()
                } catch (requestError) {
                    response = { error: requestError }
                }
                if (session !== activeSessionRef.current) {
                    closeLivePlayback(response?.liveGrant)
                    return
                }
                if (response?.live && response.liveGrant) {
                    closeLivePlayback(current.liveGrant)
                    return await parseVideoPayload(response, session, true)
                }
                error = response?.error ?? { message: 'Unable to reconnect to the live stream.' }
            }
            onCriticalError(error, session)
        } finally {
            recovery.running = false
        }
    }

    const checkLivePlayback = async (terminalError) => {
        const current = getHubState()
        const grant = current.liveGrant
        if (!grant || current.playbackFailed || liveRecoveryRef.current?.running) {
            return
        }
        const lastProgress = liveProgressRef.current
        if (!terminalError && (
            (current.playbackSettled && !current.isPlaying) ||
            (lastProgress && Date.now() - lastProgress.at < LIVE_STATUS_DELAY_MS)
        )) {
            return
        }
        const session = activeSessionRef.current
        let request = liveStatusRequestRef.current
        if (request?.grant !== grant) {
            request = { grant, result: apiClient.getLiveStreamFailure(grant) }
            liveStatusRequestRef.current = request
        }
        const relayError = await request.result
        if (liveStatusRequestRef.current === request) {
            liveStatusRequestRef.current = null
        }
        const latest = getHubState()
        if (session !== activeSessionRef.current || latest.liveGrant !== grant) {
            return
        }
        if (relayError || terminalError) {
            return recoverLivePlayback(relayError || terminalError, session, !relayError)
        }
        const progress = liveProgressRef.current
        const timeout = latest.playbackSettled ? LIVE_STALL_TIMEOUT_MS : LIVE_START_TIMEOUT_MS
        if ((!latest.playbackSettled || latest.isPlaying) && progress && Date.now() - progress.at >= timeout) {
            const message = latest.playbackSettled
                ? 'Live playback stalled. The player stopped advancing.'
                : 'The player did not render the live stream in time.'
            return recoverLivePlayback({ message }, session, true)
        }
    }

    const onVideoError = (error) => {
        addLog(error)
        const errorCode = error?.error?.code || error?.error?.errorCode
        const current = getHubState()
        if (current.live) {
            return checkLivePlayback(error)
        }
        if (current.videoUrl && [4, '4', 24001, '24001', 24003, '24003'].includes(errorCode)) {
            onCriticalError(error, activeSessionRef.current)
        }
    }

    const resetPlayer = (overrides = {}) => {
        const currentState = getHubState()
        closeLivePlayback(currentState?.liveGrant)
        if (currentState?.transcodeId) {
            closeActiveTranscode(currentState.transcodeId)
        }
        activeSessionRef.current += 1
        playbackSettledRef.current = false
        targetSeekRef.current = 0
        latestProgressRef.current = null
        liveProgressRef.current = null
        liveRecoveryRef.current = null
        loadRequestRef.current = null
        const nextState = typeof overrides === 'function'
            ? overrides(initialPlayerHubState)
            : { ...initialPlayerHubState, ...overrides }
        resetHub(nextState)
    }

    const onFirstFrameRendered = () => {
        if (!getHubState().videoUrl) {
            return
        }
        playbackSettledRef.current = true
        if (liveProgressRef.current) {
            liveProgressRef.current.at = Date.now()
        }
        sendHubData({
            playbackSettled: true,
            statusMessages: []
        }, 'player.frameRendered')
    }

    return {
        setHandlers,
        hasHandlers,
        loadVideo,
        onPauseVideo,
        onResumeVideo,
        onStopVideo,
        onProgress,
        onPlaybackComplete,
        onCriticalError,
        onVideoReady,
        onFirstFrameRendered,
        onVideoUpdate,
        onVideoError,
        checkLivePlayback,
        savePlaybackLogs,
        addLog,
        parseVideoPayload,
        resetPlayer
    }
}
