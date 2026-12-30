
import { C } from 'snowstream'

import { WatchableListPage } from './watchable-list'

export default function SeasonListPage() {
    const { currentRoute } = C.useSnowContext()

    const showId = currentRoute.routeParams.showId
    const showName = currentRoute.routeParams.showName

    const getPageTitle = (shelf, items, movies) => {
        const counts = []
        if (items.length) {
            counts.push(`${items.length} ${items.length === 1 ? 'season' : 'seasons'}`)
        }
        if (movies?.length) {
            counts.push(`${movies.length} ${movies.length === 1 ? 'movie' : 'movies'}`)
        }
        return `Found ${counts.join(' and ')} for show ${showName ?? shelf.name}`
    }

    const loadItems = (apiClient, shelfId, showPlaylisted) => {
        return apiClient.getSeasonList(showId)
    }

    const loadMovies = (apiClient) => {
        return apiClient.getShowMovies(showId)
    }

    const getJobTarget = () => {
        return {
            targetKind: 'show',
            targetId: showId
        }
    }

    const watchAll = (apiClient, shelfId) => {
        return apiClient.getPlayingQueue({ shelfId, showId })
    }

    const shuffleAll = (apiClient, shelfId) => {
        return apiClient.getPlayingQueue({ shelfId, showId, shuffle: true })
    }

    const getRemoteId = (item) => {
        if (!item) {
            return null
        }

        return item.show.remote_metadata_id
    }

    const getRemoteSource = (item) => {
        if (!item) {
            return null
        }

        return item.show.remote_metadata_source
    }

    return (
        <WatchableListPage
            getRemoteId={getRemoteId}
            getRemoteSource={getRemoteSource}
            kind="Show"
            getPageTitle={getPageTitle}
            loadItems={loadItems}
            loadMovies={loadMovies}
            getJobTarget={getJobTarget}
            watchAll={watchAll}
            shuffleAll={shuffleAll}
        />
    )
}
