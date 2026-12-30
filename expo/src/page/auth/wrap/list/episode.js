import { C } from 'snowstream'

import { WatchableListPage } from './watchable-list'

export default function EpisodeListPage() {
    const { currentRoute } = C.useSnowContext()
    const showName = currentRoute.routeParams.showName
    const seasonId = currentRoute.routeParams.seasonId
    const seasonOrder = currentRoute.routeParams.seasonOrder
    const showId = currentRoute.routeParams.showId

    if (currentRoute.routeParams.seasonKind === 'movies') {
        return (
            <WatchableListPage
                key={`movies-${showId}`}
                getPageTitle={() => showName ? `Movies for ${showName}` : 'Movies'}
                loadItems={(apiClient) => apiClient.getShowMovies(showId)}
                emptyMessage="No movies found for this show."
            />
        )
    }

    const getPageTitle = (shelf, items) => {
        const movieCount = items.filter((item) => item.model_kind === 'movie').length
        const episodeCount = items.length - movieCount
        const movieLabel = movieCount ? ` and ${movieCount} ${movieCount === 1 ? 'movie' : 'movies'}` : ''
        return `Found ${episodeCount} episodes${movieLabel} for ${showName ?? ''} season ${seasonOrder ?? ''}`
    }

    const loadItems = (apiClient, shelfId, showPlaylisted) => {
        return apiClient.getEpisodeList(shelfId, seasonId, true)
    }

    const getJobTarget = () => {
        return {
            targetKind: 'season',
            targetId: seasonId,
            seasonOrder: seasonOrder
        }
    }

    const watchAll = (apiClient, shelfId) => {
        return apiClient.getPlayingQueue({ shelfId, seasonId })
    }

    const shuffleAll = (apiClient, shelfId) => {
        return apiClient.getPlayingQueue({ shelfId, seasonId, shuffle: true })
    }
    const getRemoteId = (item) => {
        if (!item) {
            return null
        }
        return item.season.show.remote_metadata_id
    }

    const getRemoteSource = (item) => {
        if (!item) {
            return null
        }
        return item.season.show.remote_metadata_source
    }

    return (
        <WatchableListPage
            key={`season-${seasonId}`}
            getRemoteId={getRemoteId}
            getRemoteSource={getRemoteSource}
            kind="Season"
            getPageTitle={getPageTitle}
            loadItems={loadItems}
            gridKind="screencap"
            toggleShowSpoilers
            getJobTarget={getJobTarget}
            watchAll={watchAll}
            shuffleAll={shuffleAll}
        />
    )
}
