import { C, useAppContext } from 'snowstream'

export function WatchableListPage(props) {
    const { navPush, navUpdate, currentRoute, emitHubEvent } = C.useSnowContext()
    const { isAdmin, apiClient, routes } = useAppContext()

    const [shelf, setShelf] = C.React.useState(null)
    const [items, setItems] = C.React.useState(null)
    const [movies, setMovies] = C.React.useState(null)
    const [reversed, setReversed] = C.React.useState(false)

    const shelfId = currentRoute.routeParams.shelfId
    const showSpoilers = props.toggleShowSpoilers && currentRoute.routeParams.showSpoilers === 'true'
    let loadingName = currentRoute.routeParams?.shelfName ?? shelfId
    if (currentRoute.routeParams?.showName) {
        loadingName = currentRoute.routeParams?.showName
        if (currentRoute.routeParams?.seasonOrder) {
            loadingName += ` - Season ${currentRoute.routeParams?.seasonOrder}`
        }
    }
    const [showPlaylisted, setShowPlaylisted] = C.React.useState(
        currentRoute.routeParams.showPlaylisted ? currentRoute.routeParams.showPlaylisted === 'true' : false
    )
    const [togglePlaylistedEnabled, setTogglePlaylistedEnabled] = C.React.useState(true)

    C.React.useEffect(() => {
        if (!shelf && currentRoute?.routeParams) {
            apiClient.getShelf(currentRoute.routeParams.shelfId).then((response) => {
                setShelf(response)
            })
            if (props.loadMovies) {
                props.loadMovies(apiClient).then((response) => setMovies(response ?? []))
            }
            props.loadItems(apiClient, shelfId, showPlaylisted)
                .then((response) => {
                    setItems(response)
                    if (response?.length === 0 && props.toggleShowPlaylisted && !showPlaylisted) {
                        setTogglePlaylistedEnabled(false)
                        setShowPlaylisted(true)
                        props.loadItems(apiClient, shelfId, true)
                            .then((innerResponse) => {
                                setItems(innerResponse)
                            })
                    }
                })
        }
    }, [shelf, currentRoute])

    if (shelf && items && (!props.loadMovies || movies) && (items.length || movies?.length)) {
        let pageTitle = `Found ${items.length} items from shelf ${shelf.name}.`
        if (props.getPageTitle) {
            pageTitle = props.getPageTitle(shelf, items, movies)
        }

        const watchAll = () => {
            emitHubEvent('player.reset')
            props.watchAll(apiClient, shelfId).then((response) => {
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
            props.shuffleAll(apiClient, shelfId).then((response) => {
                navPush({
                    path: routes.playingQueuePlay,
                    params: {
                        playingQueueSource: response.queue.source
                    },
                    func: false
                })
            })
        }

        let Grid = C.SnowPosterGrid
        if (props.gridKind === 'screencap') {
            Grid = C.SnowScreencapGrid
        }

        let remoteId = null
        if (props.getRemoteId && items) {
            remoteId = props.getRemoteId(items[0])
        }

        let remoteSource = null
        if (props.getRemoteSource && items) {
            remoteSource = props.getRemoteSource(items[0])
        }

        const toggleReverse = () => {
            setReversed((previous) => !previous)
        }

        const gridItems = props.getGridItems ? props.getGridItems(items, movies) : items
        const displayedItems = reversed ? [...gridItems].reverse() : gridItems

        const buttons = []
        if (togglePlaylistedEnabled && props.toggleShowPlaylisted) {
            buttons.push((
                <C.SnowTextButton
                    key="toggle-playlisted"
                    title={showPlaylisted === true ? 'Hide Playlisted' : 'Show Playlisted'}
                    onPress={() => { props.toggleShowPlaylisted(routes, navPush, shelfId, showPlaylisted === true ? false : true) }}
                />
            ))
        }
        if (props.watchAll && items.length) {
            buttons.push(<C.SnowTextButton key="watch-all" title="Watch All" onPress={watchAll} />)
        }
        if (props.shuffleAll && items.length) {
            buttons.push(<C.SnowTextButton key="shuffle-all" title="Shuffle All" onPress={shuffleAll} />)
        }
        if (gridItems.length) {
            buttons.push((
                <C.SnowTextButton
                    key="reverse-order"
                    title={reversed ? 'Normal Order' : 'Reverse Order'}
                    selected={reversed}
                    onPress={toggleReverse}
                />
            ))
        }
        if (props.toggleShowSpoilers) {
            buttons.push((
                <C.SnowTextButton
                    key="toggle-spoilers"
                    title={showSpoilers ? 'Hide Spoilers' : 'Show Spoilers'}
                    selected={showSpoilers}
                    onPress={() => navUpdate({ showSpoilers: showSpoilers ? 'false' : 'true' })}
                />
            ))
        }
        if (isAdmin && props.getJobTarget) {
            buttons.push((
                <C.SnowCreateJobButton
                    key="create-job"
                    title="Create Job"
                    jobDetails={{
                        metadataId: remoteId,
                        metadataSource: remoteSource,
                        ...props.getJobTarget(shelfId)
                    }} />
            ))
        }

        return (
            <C.SnowView>
                <C.SnowText center>{pageTitle}</C.SnowText>
                <C.SnowGrid focusKey="admin-buttons">
                    {buttons}
                </C.SnowGrid>
                <Grid
                    focusStart
                    focusKey="watchable-items"
                    overlayTitle={props.overlayTitle}
                    items={displayedItems}
                    showSpoilers={showSpoilers}
                />
            </C.SnowView>
        )
    }

    if (shelf && items?.length === 0 && props.emptyMessage) {
        return <C.SnowLabel center>{props.emptyMessage}</C.SnowLabel>
    }

    return <C.SnowLabel center>Loading {loadingName}.</C.SnowLabel>
}

export default WatchableListPage
