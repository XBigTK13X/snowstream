import { C, useAppContext } from 'snowstream'

export function WatchableListPage(props) {
    const { navPush, currentRoute, emitHubEvent } = C.useSnowContext()
    const { isAdmin, apiClient, routes } = useAppContext()

    const [shelf, setShelf] = C.React.useState(null)
    const [items, setItems] = C.React.useState(null)
    const [movies, setMovies] = C.React.useState(null)
    const [reversed, setReversed] = C.React.useState(false)

    const shelfId = currentRoute.routeParams.shelfId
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
                    if (response.length === 0) {
                        if (!showPlaylisted) {
                            setTogglePlaylistedEnabled(false)
                            setShowPlaylisted(true)
                            props.loadItems(apiClient, shelfId, true)
                                .then((innerResponse) => {
                                    setItems(innerResponse)
                                })
                        }
                    }
                })
        }
    }, [shelf, currentRoute])

    if (shelf && items && (!props.loadMovies || movies) && (items.length || movies?.length)) {
        let pageTitle = `Found ${items.length} items from shelf ${shelf.name}.`
        if (props.getPageTitle) {
            pageTitle = props.getPageTitle(shelf, items)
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

        const displayedItems = reversed ? [...items].reverse() : items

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
        if (items.length) {
            buttons.push((
                <C.SnowTextButton
                    key="reverse-order"
                    title={reversed ? 'Normal Order' : 'Reverse Order'}
                    selected={reversed}
                    onPress={toggleReverse}
                />
            ))
        }
        if (isAdmin) {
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

        const itemGrid = items.length > 0 && (
            <Grid focusStart={!movies?.length} focusKey="watchable-items" overlayTitle={props.overlayTitle} items={displayedItems} />
        )
        const movieGrid = movies?.length > 0 && (
            <C.SnowPosterGrid title="Movies" focusStart={!items.length} focusKey="show-movies" items={movies} />
        )

        return (
            <C.SnowView>
                <C.SnowText center>{pageTitle}</C.SnowText>
                <C.SnowGrid focusKey="admin-buttons">
                    {buttons}
                </C.SnowGrid>
                {itemGrid && movieGrid ? (
                    <C.SnowTabs focusStart focusKey="show-media" headers={['Seasons', 'Movies']}>
                        {itemGrid}
                        {movieGrid}
                    </C.SnowTabs>
                ) : (
                    itemGrid || movieGrid
                )}
            </C.SnowView>
        )
    }

    return <C.SnowLabel center>Loading {loadingName}.</C.SnowLabel>
}

export default WatchableListPage
