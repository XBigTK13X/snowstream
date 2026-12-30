const fullFrame = { left: 0, top: 0, width: 1, height: 1 }
const unscaled = { scale: 1, offsetX: 0, offsetY: 0 }

export function cropVideoHalf(zoom, direction, videoWidth, videoHeight) {
    const crop = zoom ?? fullFrame
    if (direction === 'left' || direction === 'right') {
        if (crop.width * (videoWidth || 1920) <= 1) return zoom
        const width = crop.width / 2
        const left = crop.left + (direction === 'right' ? width : 0)
        return { ...crop, left, width }
    }

    if (crop.height * (videoHeight || 1080) <= 1) return zoom
    const height = crop.height / 2
    const top = crop.top + (direction === 'down' ? height : 0)
    return { ...crop, top, height }
}

export function fitVideoInViewport(viewport, videoWidth, videoHeight) {
    if (!(videoWidth > 0 && videoHeight > 0)) return viewport
    const fitScale = Math.min(viewport.width / videoWidth, viewport.height / videoHeight)
    return { width: videoWidth * fitScale, height: videoHeight * fitScale }
}

function constrainPan(zoom, viewport, fitted) {
    const limitX = Math.max(0, (zoom.scale * fitted.width / viewport.width - 1) / 2)
    const limitY = Math.max(0, (zoom.scale * fitted.height / viewport.height - 1) / 2)
    return {
        ...zoom,
        offsetX: Math.max(-limitX, Math.min(limitX, zoom.offsetX)),
        offsetY: Math.max(-limitY, Math.min(limitY, zoom.offsetY))
    }
}

function getPanZoom(zoom, viewport, fitted) {
    if (!zoom) return unscaled
    if (zoom.width === undefined) return constrainPan(zoom, viewport, fitted)

    const scale = Math.max(
        viewport.width / (zoom.width * fitted.width),
        viewport.height / (zoom.height * fitted.height)
    )
    return {
        scale,
        offsetX: (0.5 - zoom.left - zoom.width / 2) * scale * fitted.width / viewport.width,
        offsetY: (0.5 - zoom.top - zoom.height / 2) * scale * fitted.height / viewport.height
    }
}

export function getVisibleVideoCrop(zoom, viewport, fitted) {
    if (!zoom || zoom.width !== undefined) return zoom

    const { scale, offsetX, offsetY } = getPanZoom(zoom, viewport, fitted)
    const visibleWidth = viewport.width / (scale * fitted.width)
    const visibleHeight = viewport.height / (scale * fitted.height)
    const left = Math.max(0, 0.5 - (0.5 + offsetX) * visibleWidth)
    const top = Math.max(0, 0.5 - (0.5 + offsetY) * visibleHeight)
    const right = Math.min(1, 0.5 + (0.5 - offsetX) * visibleWidth)
    const bottom = Math.min(1, 0.5 + (0.5 - offsetY) * visibleHeight)
    return { left, top, width: right - left, height: bottom - top }
}

export function moveVideoZoom(zoom, start, current, viewport, fitted, maxScale) {
    const initial = getPanZoom(zoom, viewport, fitted)
    const factor = current.distance / start.distance
    const scale = Math.max(1, Math.min(Math.max(maxScale, initial.scale), initial.scale * factor))
    if (scale === 1) return null

    return constrainPan({
        scale,
        offsetX: current.xx - (start.xx - initial.offsetX) * scale / initial.scale,
        offsetY: current.yy - (start.yy - initial.offsetY) * scale / initial.scale
    }, viewport, fitted)
}

export function getVideoZoomTransform(zoom, viewport, fitted) {
    if (!zoom || !viewport?.width || !viewport?.height) return undefined

    const { scale, offsetX, offsetY } = getPanZoom(zoom, viewport, fitted)
    return [
        { translateX: offsetX * viewport.width },
        { translateY: offsetY * viewport.height },
        { scale }
    ]
}
