import React from 'react'
import { Platform, Pressable, Text, View } from 'react-native'
import Snow from '@snowsuite/expo-snowui'
import { cropVideoHalf, getVisibleVideoCrop, moveVideoZoom } from '../../player/video-zoom'

const fill = {
    position: 'absolute',
    top: 0,
    right: 0,
    bottom: 0,
    left: 0
}

const badge = {
    position: 'absolute',
    borderRadius: 8,
    paddingHorizontal: 14,
    paddingVertical: 8,
    backgroundColor: 'rgba(0, 0, 0, 0.75)'
}

const label = { color: 'white', fontSize: 18 }
const directions = [
    { arrow: '↑', style: { top: 16, alignSelf: 'center' } },
    { arrow: '↓', style: { bottom: 16, alignSelf: 'center' } },
    { arrow: '←', style: { left: 16 } },
    { arrow: '→', style: { right: 16 } }
]
const centerVertically = { justifyContent: 'center' }
const instructions = { top: 16, left: 16 }
const done = { top: 16, right: 16 }
const touchLayer = Platform.OS === 'web' ? { ...fill, touchAction: 'none' } : fill
const arrowKeys = new Map([
    ['ArrowUp', 'up'],
    ['ArrowDown', 'down'],
    ['ArrowLeft', 'left'],
    ['ArrowRight', 'right']
])

function DirectionHints() {
    return (
        <View pointerEvents="none" style={[fill, centerVertically]}>
            {directions.map(({ arrow, style }) => (
                <View key={arrow} style={[badge, style]}>
                    <Text style={label}>{arrow}</Text>
                </View>
            ))}
        </View>
    )
}

function getGesturePoint(event, viewport) {
    const [first, second] = event.nativeEvent.touches
    if (!first) return null

    const deltaX = second ? second.pageX - first.pageX : 0
    const deltaY = second ? second.pageY - first.pageY : 0
    return {
        xx: (first.locationX + deltaX / 2) / viewport.width - 0.5,
        yy: (first.locationY + deltaY / 2) / viewport.height - 0.5,
        distance: second ? Math.max(1, Math.hypot(deltaX, deltaY)) : 1,
        firstId: first.identifier,
        secondId: second?.identifier
    }
}

export default function VideoZoomOverlay({ viewport, fitted, videoWidth, videoHeight }) {
    const { getHubState, sendHubData, emitHubEvent } = Snow.useSnowContext()
    const gestureRef = React.useRef(null)

    React.useEffect(() => {
        if (Platform.OS !== 'web') return

        const handleKey = (event) => {
            if (event.altKey || event.ctrlKey || event.metaKey) return

            const direction = arrowKeys.get(event.key)
            const apply = event.key === 'Enter' || event.key === 'Escape'
            const current = getHubState()
            if (!current.zoomEditing || (!direction && !apply)) return

            event.preventDefault()
            event.stopPropagation()
            if (apply) {
                emitHubEvent('player.resume')
                return
            }

            const crop = getVisibleVideoCrop(current.videoZoom, viewport, fitted)
            const videoZoom = cropVideoHalf(crop, direction, videoWidth, videoHeight)
            if (videoZoom !== crop) {
                gestureRef.current = null
                sendHubData({ videoZoom })
            }
        }

        window.addEventListener('keydown', handleKey, true)
        return () => window.removeEventListener('keydown', handleKey, true)
    }, [emitHubEvent, fitted, getHubState, sendHubData, videoHeight, videoWidth, viewport])

    if (Platform.isTV) {
        return <DirectionHints />
    }

    const maxScale = Math.max(1, Math.min(videoWidth || viewport.width, videoHeight || viewport.height))

    const startGesture = (event) => {
        const point = getGesturePoint(event, viewport)
        gestureRef.current = point ? { point, zoom: getHubState().videoZoom, viewport, fitted } : null
    }

    const moveGesture = (event) => {
        const current = getGesturePoint(event, viewport)
        if (!current || !getHubState().zoomEditing) return

        const gesture = gestureRef.current
        if (!gesture || gesture.viewport !== viewport || gesture.fitted !== fitted ||
            gesture.point.firstId !== current.firstId || gesture.point.secondId !== current.secondId) {
            startGesture(event)
            return
        }

        const videoZoom = moveVideoZoom(gesture.zoom, gesture.point, current, viewport, fitted, maxScale)
        sendHubData({ videoZoom })
    }

    const endGesture = () => {
        gestureRef.current = null
    }

    return (
        <View style={fill}>
            <View
                collapsable={false}
                style={touchLayer}
                onStartShouldSetResponder={() => true}
                onResponderGrant={startGesture}
                onResponderStart={startGesture}
                onResponderMove={moveGesture}
                onResponderEnd={startGesture}
                onResponderRelease={endGesture}
                onResponderTerminate={endGesture}
            />
            {Platform.OS === 'web' ? <DirectionHints /> : null}
            <View pointerEvents="none" style={[badge, instructions]}>
                <Text style={label}>
                    {Platform.OS === 'web' ? 'Arrow keys or pinch to zoom' : 'Pinch to zoom, drag to pan'}
                </Text>
            </View>
            <Pressable
                accessibilityRole="button"
                onPress={() => emitHubEvent('player.resume')}
                style={[badge, done]}
            >
                <Text style={label}>Done</Text>
            </Pressable>
        </View>
    )
}
