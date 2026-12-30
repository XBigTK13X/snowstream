import React from 'react'
import Snow from '@snowsuite/expo-snowui'
import { Asset } from '../asset'
import { useAppContext } from '../app-context'

export function SnowScreencapGrid(props) {
    const { apiClient, navToItem } = useAppContext()
    const { SnowStyle } = Snow.useSnowContext(props)

    const hideSpoilers = (item) => !props.showSpoilers && !props.disableWatched && !item.watched

    const getImageUrl = (item) => {
        if (item.model_kind === 'movie') {
            return item.poster_image?.thumbnail_web_path
        }
        if (hideSpoilers(item)) {
            return null
        }
        let thumbnailUrl = null
        if (item.thumbnail_web_path) {
            thumbnailUrl = item.thumbnail_web_path
        }
        if (item.screencap_image) {
            thumbnailUrl = item.screencap_image.thumbnail_web_path
        }
        return thumbnailUrl
    }
    const getItemImageSource = (item) => {
        if (item.model_kind === 'movie') {
            return null
        }
        if (hideSpoilers(item)) {
            return Asset.image.spoiler.screencap
        }
        return null
    }

    const getItemImageFallback = (item) => {
        return item.model_kind === 'movie' ? Asset.image.missing.poster : Asset.image.missing.screencap
    }

    const getItemName = (item) => {
        if (item.model_kind === 'movie') {
            return item.name
        }
        if (hideSpoilers(item)) {
            return item?.name?.split(' - ')[0]
        }
        return item.name
    }

    const onLongPress = (item) => {
        apiClient.toggleItemWatched(item)
    }
    const getItemToggleStatus = (item) => {
        return !props.disableWatched && item.watched
    }

    let scaleProps = {}
    scaleProps.itemsPerRow = 4
    if (SnowStyle.isPortrait) {
        scaleProps.itemsPerRow = 2
        scaleProps.itemsPerPage = 10
    }

    return (
        <Snow.FillView>
            {props.title ?
                <Snow.Label>
                    {props.title} ({props.items.length})
                </Snow.Label>
                : null}
            <Snow.ImageGrid
                {...scaleProps}
                overlayTitle={props.overlayTitle}
                focusStart={props.focusStart}
                focusKey={props.focusKey}
                parentPath={props.parentPath}
                xx={props.xx}
                yy={props.yy}
                snowStyle={props.snowStyle}
                items={props.items}
                wideImage={true}
                longPressToggle={true}
                disableToggle={props.disableWatched}
                getItemName={getItemName}
                getItemImageUrl={getImageUrl}
                getItemImageSource={getItemImageSource}
                getItemImageFallback={getItemImageFallback}
                getItemToggleStatus={getItemToggleStatus}
                onPress={navToItem}
                onLongPress={onLongPress} />
        </Snow.FillView>
    )
}

export default SnowScreencapGrid
