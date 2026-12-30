import database.operation.movie as db_movie
import database.operation.show as db_show


def get_show_movies(ticket, show_id):
    parent_show = db_show.get_show_by_id(ticket=ticket, show_id=show_id)
    if not parent_show:
        return []
    return db_movie.get_movie_list(
        ticket=ticket, shelf_id=parent_show.shelf.id, show_id=show_id, load_files=False
    )


def insert_show_movies(ticket, episodes):
    if not episodes:
        return episodes
    movies_by_season = {}
    for entry in get_show_movies(ticket, episodes[0].season.show.id):
        if entry.after_season is not None and entry.after_episode is not None:
            movies_by_season.setdefault(entry.after_season, []).append(entry)
    if not movies_by_season:
        return episodes

    entries = []
    inserted_movie_ids = set()
    for episode in episodes:
        entries.append(episode)
        episode_start = episode.episode_order_counter
        episode_end = episode.episode_end_order_counter or episode_start
        for entry in movies_by_season.get(episode.season.season_order_counter, []):
            if entry.id not in inserted_movie_ids and episode_start <= entry.after_episode <= episode_end:
                entries.append(entry)
                inserted_movie_ids.add(entry.id)
    return entries
