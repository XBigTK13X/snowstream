import { C, useAppContext } from 'snowstream'

export default function PlaylistDetailsPage() {
    const { currentRoute, navPush, emitHubEvent } = C.useSnowContext()
    const { apiClient, clientOptions, routes } = useAppContext()

    const tagId = currentRoute.routeParams.tagId
    const tagName = currentRoute.routeParams.tagName

    const [playlistItems, setPlaylistItems] = C.React.useState(null)
    const [reversed, setReversed] = C.React.useState(false)

    C.React.useEffect(() => {
        if (!playlistItems) {
            apiClient.getPlaylist(tagId).then((response) => {
                setPlaylistItems(response)
            })
        }
    }, [playlistItems, tagId])
    if (!playlistItems) {
        return <C.Text>Loading playlist {tagName ?? ''}.</C.Text>
    }

    const watchAll = () => {
        emitHubEvent('player.reset')
        return apiClient
            .getPlayingQueue({ tagId, deviceProfile: clientOptions?.deviceProfile })
            .then(response => {
                if (!response?.queue?.source || !response?.queue?.content?.length) {
                    return
                }
                navPush({
                    path: routes.playingQueuePlay,
                    params: {
                        playingQueueSource: response.queue.source
                    },
                    func: false
                })
            })
    }

    const shuffleAll = () => {
        emitHubEvent('player.reset')
        return apiClient
            .getPlayingQueue({ tagId, shuffle: true, deviceProfile: clientOptions?.deviceProfile })
            .then(response => {
                if (!response?.queue?.source || !response?.queue?.content?.length) {
                    return
                }
                navPush({
                    path: routes.playingQueuePlay,
                    params: {
                        playingQueueSource: response.queue.source
                    },
                    func: false
                })
            })
    }

    const toggleReverse = () => {
        setReversed((previous) => !previous)
    }

    const displayedItems = reversed ? [...playlistItems].reverse() : playlistItems

    return (
        <C.SnowView>
            <C.SnowText>Found {playlistItems.length} items from playlist {tagName}.</C.SnowText>
            <C.SnowGrid focusKey="page-entry">
                <C.SnowTextButton title="Watch All" onPress={watchAll} />
                <C.SnowTextButton title="Shuffle" onPress={shuffleAll} />
                <C.SnowTextButton
                    title={reversed ? 'Normal Order' : 'Reverse Order'}
                    selected={reversed}
                    onPress={toggleReverse}
                />
            </C.SnowGrid>
            <C.SnowPosterGrid focusStart focusKey="playlist-list" items={displayedItems} />
        </C.SnowView>
    )
}
