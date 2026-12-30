from database.operation.db_internal import dbi
import util

import database.operation.shelf as db_shelf
import database.operation.movie as db_movie
import database.operation.show_episode as db_episode


def movie_placement(movie):
    if movie.after_season is None or movie.after_episode is None:
        return (float("inf"), float("inf"))
    return (movie.after_season, movie.after_episode)


def get_continue_watching_list(ticket: dbi.Ticket):
    with dbi.session() as db:
        results = []
        skip_movie = {}
        in_progress = []
        movies_in_progress = (
            db.query(dbi.dm.WatchProgress)
            .filter(
                dbi.dm.WatchProgress.client_device_user_id.in_(ticket.watch_group),
                dbi.dm.WatchProgress.movie_id != None,
            )
            .options(
                dbi.orm.joinedload(dbi.dm.WatchProgress.movie).joinedload(
                    dbi.dm.Movie.shelf
                )
            )
            .all()
        )
        if movies_in_progress:
            for progress in movies_in_progress:
                movie = dbi.dm.set_primary_images(progress.movie)
                movie.progress_at = progress.updated_at
                skip_movie[movie.id] = True
                in_progress.append(movie)

        skip_episode = {}
        episodes_in_progress = (
            db.query(dbi.dm.WatchProgress)
            .filter(
                dbi.dm.WatchProgress.client_device_user_id.in_(ticket.watch_group),
                dbi.dm.WatchProgress.show_episode_id != None,
            )
            .options(
                dbi.orm.joinedload(dbi.dm.WatchProgress.show_episode)
                .joinedload(dbi.dm.ShowEpisode.season)
                .joinedload(dbi.dm.ShowSeason.show)
                .joinedload(dbi.dm.Show.shelf)
            )
            .order_by(dbi.desc(dbi.dm.WatchProgress.updated_at))
            .all()
        )

        if episodes_in_progress:
            show_dedupe = {}
            delete_progress = []
            for progress in episodes_in_progress:
                episode = progress.show_episode
                if episode.season.season_order_counter == 0:
                    continue
                if episode.season.show.id in show_dedupe:
                    delete_progress.append(progress.id)
                    continue
                episode.progress_at = progress.updated_at
                skip_episode[episode.season.show.id] = True
                show = episode.season.show
                show = dbi.dm.set_primary_images(show)
                progress.show_episode.poster_image = show.poster_image
                if not episode.name:
                    db.expunge(episode)
                    episode.name = f"{show.name} - {util.get_episode_slug(episode)}"
                in_progress.append(episode)
                show_dedupe[progress.show_episode.season.show.id] = True
            if delete_progress:
                db.query(dbi.dm.WatchProgress).filter(
                    dbi.dm.WatchProgress.id.in_(delete_progress)
                ).delete()

        if in_progress:
            in_progress.sort(key=lambda xx: xx.progress_at, reverse=True)
            results.append(
                {"kind": "in_progress", "name": "Progress", "items": in_progress}
            )

        unwatched_movies = []
        new_episodes = []
        new_seasons = []
        new_shows = []
        shelves = db_shelf.get_shelf_list(ticket=ticket)
        for shelf in shelves:
            if shelf.kind == "Movies":
                movies = db_movie.get_movie_list(
                    ticket=ticket,
                    shelf_id=shelf.id,
                    only_unwatched=True,
                    load_files=False,
                )
                if not movies:
                    continue
                unwatched_movies += [xx for xx in movies if not xx.id in skip_movie]
            if shelf.kind == "Shows":
                first_episodes = db_episode.get_show_episode_list(
                    ticket=ticket,
                    shelf_id=shelf.id,
                    include_specials=False,
                    first_per_show=True,
                    load_episode_files=False,
                    only_with_video=True,
                )
                unwatched_episodes = db_episode.get_show_episode_list(
                    ticket=ticket,
                    shelf_id=shelf.id,
                    include_specials=False,
                    only_unwatched=True,
                    first_per_show=True,
                    load_episode_files=False,
                    only_with_video=True,
                )
                next_episode_by_show = {
                    episode.season.show.id: episode for episode in unwatched_episodes
                }
                show_movies = db_movie.get_movie_list(
                    ticket=ticket,
                    shelf_id=shelf.id,
                    only_show_movies=True,
                    only_unwatched=True,
                    load_files=False,
                )
                next_movie_by_show = {}
                for movie in sorted(show_movies, key=movie_placement):
                    next_movie_by_show.setdefault(movie.show_id, movie)

                for first_episode in first_episodes:
                    show_id = first_episode.season.show.id
                    episode = next_episode_by_show.get(show_id)
                    movie = next_movie_by_show.get(show_id)
                    if movie and (
                        not episode or movie_placement(movie) < (
                            episode.season.season_order_counter, episode.episode_order_counter,
                        )
                    ):
                        if movie.id not in skip_movie:
                            if movie.after_season is None or movie.after_episode is None:
                                new_seasons.append(movie)
                            else:
                                new_episodes.append(movie)
                        continue
                    if not episode or show_id in skip_episode:
                        continue
                    if first_episode.id == episode.id:
                        new_shows.append(episode)
                    elif episode.episode_order_counter > 1:
                        new_episodes.append(episode)
                    else:
                        new_seasons.append(episode)

        if new_episodes:
            results.append(
                {
                    "kind": "next_episodes",
                    "name": "Episodes",
                    "items": new_episodes,
                }
            )
        if new_seasons:
            results.append(
                {"kind": "new_seasons", "name": "Seasons", "items": new_seasons}
            )
        if new_shows:
            results.append({"kind": "new_shows", "name": "Shows", "items": new_shows})
        if unwatched_movies:
            results.append(
                {"kind": "new_movies", "name": "Movies", "items": unwatched_movies}
            )

        return results
