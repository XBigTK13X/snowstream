import React from 'react'
import Snow from '@snowsuite/expo-snowui'
import {
    AppState,
    Platform,
    TVEventControl,
    TVEventHandler,
    View
} from 'react-native'
import { useKeepAwake } from 'expo-keep-awake'
import util from '../util'
import SnowVideoControls from './snow-video-controls'
import VideoZoomOverlay from './video/video-zoom-overlay'
import { useAppContext } from '../app-context'
import { cropVideoHalf, fitVideoInViewport, getVideoZoomTransform } from '../player/video-zoom'

const videoContainer = { flex: 1, width: '100%', height: '100%', backgroundColor: 'black', overflow: 'hidden' }
const videoLayer = { flex: 1, width: '100%', height: '100%' }
const cropDirections = new Set(['up', 'down', 'left', 'right'])

function resolveVideoView(kind) {
    if (kind === 'web') {
        return require('./video/web-video-view').default
    }
    if (kind === 'null') {
        return require('./video/null-video-view').default
    }
    if (kind === 'exo') {
        return require('./video/exo-video-view').default
    }
    return require('./video/mpv-video-view').default
}

function VideoContent({ playerKind, clientOptions }) {
    const { useHubState } = Snow.useSnowContext()

    const videoUrl = useHubState((state) => state?.videoUrl)
    const playbackSettled = useHubState((state) => state?.playbackSettled)
    const rawMessages = useHubState((state) => state?.statusMessages)
    const zoomEditing = useHubState((state) => state?.zoomEditing)
    const zoom = useHubState((state) => state?.videoZoom)
    const videoWidth = useHubState((state) => state?.videoWidth)
    const videoHeight = useHubState((state) => state?.videoHeight)

    const [pulseDots, setPulseDots] = React.useState('.')
    const [viewport, setViewport] = React.useState(null)
    const fitted = React.useMemo(
        () => viewport && fitVideoInViewport(viewport, videoWidth, videoHeight),
        [viewport, videoWidth, videoHeight]
    )

    React.useEffect(() => {
        if (playbackSettled) {
            return
        }

        const intervalId = setInterval(() => {
            setPulseDots((prev) => {
                if (prev === '.') return '..'
                if (prev === '..') return '...'
                return '.'
            })
        }, 350)

        return () => {
            clearInterval(intervalId)
        }
    }, [playbackSettled])

    const statusMessages = rawMessages?.length > 0 ? rawMessages : ['Preparing the video']
    const VideoView = videoUrl ? resolveVideoView(playerKind) : null
    const transform = getVideoZoomTransform(zoom, viewport, fitted)

    const onLayout = ({ nativeEvent: { layout } }) => {
        const { width, height } = layout
        if (width > 0 && height > 0) {
            setViewport((previous) => (
                previous?.width === width && previous?.height === height ? previous : { width, height }
            ))
        }
    }

    return (
        <View style={videoContainer} onLayout={onLayout}>
            <View collapsable={false} style={[videoLayer, transform && { transform }]}>
                {VideoView ? <VideoView clientOptions={clientOptions} /> : null}
            </View>
            {clientOptions?.nightFilter && VideoView ? (
                <View
                    pointerEvents="none"
                    style={{
                        position: 'absolute',
                        top: 0,
                        left: 0,
                        right: 0,
                        bottom: 0,
                        backgroundColor: 'rgb(10, 10, 25)',
                        opacity: 0.45
                    }}
                />
            ) : null}
            {!playbackSettled && statusMessages.length > 0 ? (
                <View
                    pointerEvents="none"
                    style={{
                        position: 'absolute',
                        top: 0,
                        left: 0,
                        right: 0,
                        bottom: 0,
                        justifyContent: 'flex-start',
                        alignItems: 'center',
                        backgroundColor: 'black',
                        paddingTop: 64,
                        paddingHorizontal: 32
                    }}
                >
                    <View style={{ alignItems: 'center' }}>
                        {statusMessages.map((msg, index) => {
                            const isLatest = index === statusMessages.length - 1
                            const textContent = isLatest ? `${msg}${pulseDots}` : msg
                            return (
                                <Snow.Text
                                    key={index}
                                    style={{
                                        fontSize: 15,
                                        opacity: isLatest ? 0.95 : 0.45,
                                        marginVertical: 3
                                    }}
                                >
                                    {textContent}
                                </Snow.Text>
                            )
                        })}
                    </View>
                </View>
            ) : null}
            {zoomEditing && playbackSettled && viewport ? (
                <VideoZoomOverlay
                    viewport={viewport}
                    fitted={fitted}
                    videoWidth={videoWidth}
                    videoHeight={videoHeight}
                />
            ) : null}
        </View>
    )
}

export default function SnowVideoPlayer(props) {
    const {
        pushModal,
        popModal,
        openOverlay,
        closeOverlay,
        getHubState,
        sendHubData,
        emitHubEvent,
        useHubState
    } = Snow.useSnowContext()

    const { apiClient, config, clientOptions } = useAppContext()

    const videoUrl = useHubState((state) => state?.videoUrl)
    const isVideoViewReady = useHubState((state) => state?.isVideoViewReady)
    const isPlaying = useHubState((state) => state?.isPlaying)
    const controlsVisible = useHubState((state) => state?.controlsVisible)
    const logsVisible = useHubState((state) => state?.logsVisible)
    const zoomEditing = useHubState((state) => state?.zoomEditing)
    const isMuted = useHubState((state) => state?.isMuted) ?? (Platform.OS === 'web')

    const hubPlayerKind = useHubState((state) => state?.playerKind)
    const playerKind = Platform.OS === 'web' ? 'web' : (hubPlayerKind || 'mpv')

    if (Platform.OS !== 'web') {
        useKeepAwake()
    }

    React.useEffect(() => {
        const appStateSubscription = AppState.addEventListener('change', (appState) => {
            if (appState === 'background') {
                emitHubEvent('player.stop')
            }
        })

        return () => {
            appStateSubscription.remove()
        }
    }, [emitHubEvent])

    React.useEffect(() => {
        if (controlsVisible && isPlaying) {
            emitHubEvent('player.pause')
        }
    }, [controlsVisible, isPlaying, emitHubEvent])

    React.useEffect(() => {
        if (!Platform.isTV || !zoomEditing) return

        if (Platform.OS === 'ios') TVEventControl.enableTVMenuKey()

        const subscription = TVEventHandler.addListener(({ eventType, eventKeyAction }) => {
            const current = getHubState()
            if (!current.zoomEditing || eventKeyAction === 0) return

            if (Platform.OS === 'ios' && eventType === 'menu') {
                emitHubEvent('player.resume')
            } else if (current.playbackSettled && cropDirections.has(eventType)) {
                const videoZoom = cropVideoHalf(current.videoZoom, eventType, current.videoWidth, current.videoHeight)
                if (videoZoom !== current.videoZoom) sendHubData({ videoZoom })
            }
        })

        return () => {
            subscription.remove()
            if (Platform.OS === 'ios') TVEventControl.disableTVMenuKey()
        }
    }, [zoomEditing, getHubState, sendHubData, emitHubEvent])

    React.useEffect(() => {
        pushModal({
            props: {
                assignFocus: false,
                onRequestClose: () => {
                    const current = getHubState()
                    if (current?.zoomEditing) {
                        emitHubEvent('player.resume')
                    } else if (!current?.controlsVisible && !current?.logsVisible) {
                        emitHubEvent('player.stop')
                    }
                }
            },
            render: () => {
                return <VideoContent playerKind={playerKind} clientOptions={clientOptions} />
            }
        })

        return () => {
            popModal()
        }
    }, [playerKind, clientOptions])

    const canShowOverlay = (!zoomEditing || Platform.isTV) && (Platform.OS !== 'web' || !isMuted)

    React.useEffect(() => {
        if (videoUrl && isVideoViewReady && !controlsVisible && canShowOverlay) {
            openOverlay({
                props: {
                    canFocus: true,
                    focusStart: true,
                    boundary: 'video-player',
                    focusKey: 'video-player',
                    onPress: () => {
                        emitHubEvent(getHubState().zoomEditing ? 'player.resume' : 'player.pause')
                    }
                }
            })

            return () => {
                closeOverlay()
            }
        } else {
            closeOverlay()
        }
    }, [videoUrl, isVideoViewReady, controlsVisible, canShowOverlay])

    React.useEffect(() => {
        if (controlsVisible && videoUrl) {
            pushModal({
                props: {
                    transparent: true,
                    boundary: 'video-controls',
                    scroll: true,
                    onRequestClose: () => {
                        emitHubEvent('player.resume')
                    }
                },
                render: (modalProps) => {
                    return <SnowVideoControls {...modalProps} apiClient={apiClient} clientOptions={clientOptions} />
                }
            })

            return () => {
                popModal()
            }
        }
    }, [controlsVisible, videoUrl, apiClient])

    React.useEffect(() => {
        if (logsVisible && videoUrl) {
            const currentLogs = getHubState().logs || []
            pushModal({
                props: {
                    black: true,
                    scroll: true,
                    onRequestClose: () => {
                        sendHubData({ logsVisible: false }, 'player.logsClosed')
                    }
                },
                render: () => {
                    return (
                        <Snow.Grid
                            focusStart
                            focusKey="log-entry"
                            itemsPerRow={1}
                            itemsPerPage={1}
                            items={currentLogs}
                            renderItem={(log) => {
                                return (
                                    <Snow.View>
                                        <Snow.Target />
                                        <Snow.Text shrink>{log}</Snow.Text>
                                    </Snow.View>
                                )
                            }} />
                    )
                }
            })

            return () => {
                popModal()
            }
        }
    }, [logsVisible, videoUrl])

    if (config?.debugVideoPlayer) {
        util.log(videoUrl)
    }

    return <View style={{ flex: 1, backgroundColor: 'black' }} />
}
