from database.operation.db_internal import dbi

import random
import snow_media.planner
import database.operation.show_episode as db_episode
from database.operation.show_movie import insert_show_movies
import database.operation.playlist as db_playlist

PLAYLIST_SHUFFLE_LIMIT = 200


def get_movie_watch_counts(ticket: dbi.dm.Ticket, movie_ids: list[int]):
    if not movie_ids or not getattr(ticket, "watch_group", None):
        return {}
    with dbi.session() as db:
        count_rows = (
            db.query(
                dbi.dm.WatchCount.movie_id,
                dbi.func.sum(dbi.dm.WatchCount.amount),
            )
            .filter(
                dbi.dm.WatchCount.client_device_user_id.in_(ticket.watch_group),
                dbi.dm.WatchCount.movie_id.in_(movie_ids),
            )
            .group_by(dbi.dm.WatchCount.movie_id)
            .all()
        )
        watched_rows = (
            db.query(dbi.dm.Watched.movie_id)
            .filter(
                dbi.dm.Watched.client_device_user_id.in_(ticket.watch_group),
                dbi.dm.Watched.movie_id.in_(movie_ids),
            )
            .distinct()
            .all()
        )
    counts = {movie_id: int(total or 0) for movie_id, total in count_rows}
    for (movie_id,) in watched_rows:
        if counts.get(movie_id, 0) < 1:
            counts[movie_id] = 1
    return counts


def get_watch_count(entry, movie_watch_counts=None):
    if movie_watch_counts is not None and getattr(entry, "model_kind", None) == "movie":
        return movie_watch_counts.get(entry.id, 0)
    amount = 0
    if entry.watch_count and entry.watch_count.amount is not None:
        amount = entry.watch_count.amount
    if getattr(entry, "watched", False) and amount < 1:
        return 1
    return amount


def select_random_episodes(show_episode_lists, max_count):
    if max_count <= 0:
        return []
    tiers_by_count = {}
    seen_episode_ids = set()
    for show_index, episodes in enumerate(show_episode_lists):
        for episode in episodes:
            if episode.id in seen_episode_ids:
                continue
            seen_episode_ids.add(episode.id)
            watch_count = get_watch_count(episode)
            show_buckets = tiers_by_count.setdefault(watch_count, {})
            show_buckets.setdefault(show_index, []).append(episode)

    selected_episodes = []
    for watch_count in sorted(tiers_by_count.keys()):
        if len(selected_episodes) >= max_count:
            break
        buckets = []
        for show_episodes in tiers_by_count[watch_count].values():
            random.shuffle(show_episodes)
            buckets.append(show_episodes)
        while buckets and len(selected_episodes) < max_count:
            random.shuffle(buckets)
            next_buckets = []
            for bucket in buckets:
                if len(selected_episodes) >= max_count:
                    break
                selected_episodes.append(bucket.pop(0))
                if bucket:
                    next_buckets.append(bucket)
            buckets = next_buckets
    return selected_episodes


def build_playlist_queue_entries(
    ticket: dbi.dm.Ticket,
    tag_id: int,
    shelf_id: int = None,
    shuffle: bool = False,
):
    playlist = db_playlist.get_playlist_by_tag_id(ticket=ticket, tag_id=tag_id)
    if not playlist:
        return []

    if not shuffle:
        queue_entries = []
        seen_movie_ids = set()
        seen_episode_ids = set()
        for entry in playlist:
            if entry.model_kind == "movie":
                if entry.id not in seen_movie_ids:
                    seen_movie_ids.add(entry.id)
                    queue_entries.append(entry)
            elif entry.model_kind == "show":
                episodes = db_episode.get_show_episode_list(
                    ticket=ticket,
                    shelf_id=shelf_id,
                    show_id=entry.id,
                    trim_episode_files=True,
                )
                for episode in episodes:
                    if (
                        episode.season.season_order_counter > 0
                        and episode.id not in seen_episode_ids
                    ):
                        seen_episode_ids.add(episode.id)
                        queue_entries.append(episode)
        return queue_entries

    movies = []
    seen_movie_ids = set()
    shows = []
    for entry in playlist:
        if entry.model_kind == "movie":
            if entry.id not in seen_movie_ids:
                seen_movie_ids.add(entry.id)
                movies.append(entry)
        elif entry.model_kind == "show":
            shows.append(entry)

    movie_watch_counts = get_movie_watch_counts(
        ticket=ticket,
        movie_ids=[movie.id for movie in movies],
    )

    if movies and not shows:
        queue_entries = list(movies)
        random.shuffle(queue_entries)
        return sorted(
            queue_entries,
            key=lambda entry: get_watch_count(entry, movie_watch_counts),
        )

    remaining_slots = max(0, PLAYLIST_SHUFFLE_LIMIT - len(movies))
    show_episode_lists = []
    if shows and remaining_slots > 0:
        for show in shows:
            episodes = db_episode.get_show_episode_list(
                ticket=ticket,
                shelf_id=shelf_id,
                show_id=show.id,
                trim_episode_files=True,
            )
            regular_episodes = [
                episode
                for episode in episodes
                if episode.season.season_order_counter > 0
            ]
            if regular_episodes:
                show_episode_lists.append(regular_episodes)

    selected_episodes = select_random_episodes(show_episode_lists, remaining_slots)
    queue_entries = movies + selected_episodes
    random.shuffle(queue_entries)
    return sorted(
        queue_entries,
        key=lambda entry: get_watch_count(entry, movie_watch_counts),
    )

def create_playing_queue(ticket:dbi.dm.Ticket, source:str, length:int, content:str):
    with dbi.session() as db:
        dbm = dbi.dm.PlayingQueue()
        dbm.client_device_user_id = ticket.cduid
        dbm.source = source
        dbm.content = content
        dbm.progress = 0
        dbm.length = length
        db.add(dbm)
        db.commit()
        db.refresh(dbm)
        return dbm

def delete_playing_queue(playing_queue_id:int):
    with dbi.session() as db:
        db.query(dbi.dm.PlayingQueue).filter(
            dbi.dm.PlayingQueue.id == playing_queue_id
        ).delete()
        db.commit()
        return True

def update_playing_queue(ticket:dbi.dm.Ticket, source:str, progress:int):
    with dbi.session() as db:
        existing = db.query(dbi.dm.PlayingQueue).filter(
            dbi.dm.PlayingQueue.client_device_user_id == ticket.cduid,
            dbi.dm.PlayingQueue.source == source
        ).first()
        if not existing:
            return None
        existing.progress = progress
        db.commit()
        return existing

def split_content(csv_content):
    entries = csv_content.split(',')
    results = []
    for entry in entries:
        parts = entry.split('-')
        if len(parts) == 2:
            results.append({
                'kind': parts[0],
                'id': int(parts[1])

            })
    return results


def resolve_queue_video_files(entries: list, device_profile: str = None):
    movie_ids = list({entry['id'] for entry in entries if entry.get('kind') == 'm'})
    if not movie_ids:
        return entries

    video_files_by_movie = {}
    with dbi.session() as db:
        rows = (
            db.query(
                dbi.dm.MovieVideoFile.movie_id,
                dbi.dm.VideoFile.id,
                dbi.dm.VideoFile.kind,
                dbi.dm.VideoFile.version,
            )
            .join(
                dbi.dm.VideoFile,
                dbi.dm.VideoFile.id == dbi.dm.MovieVideoFile.video_file_id,
            )
            .filter(dbi.dm.MovieVideoFile.movie_id.in_(movie_ids))
            .all()
        )
        for movie_id, video_file_id, kind, version in rows:
            video_file = dbi.dm.Stub()
            video_file.id = video_file_id
            video_file.kind = kind
            video_file.version = version
            video_files_by_movie.setdefault(movie_id, []).append(video_file)

    selected_by_movie = {}
    for movie_id, video_files in video_files_by_movie.items():
        video_files.sort(
            key=lambda video_file: (
                'main_feature' not in (video_file.kind or ''),
                'extra' in (video_file.kind or ''),
                video_file.id or 0,
            )
        )
        non_extra_files = [
            video_file
            for video_file in video_files
            if 'extra' not in (video_file.kind or '')
        ]
        has_versions = any(video_file.version for video_file in non_extra_files)
        selected = snow_media.planner.select_video_file(
            device_profile=device_profile,
            video_files=video_files,
        )
        if selected:
            version = selected.version
            if has_versions and not version:
                version = 'default'
            selected_by_movie[movie_id] = (selected.id, version)

    for entry in entries:
        if entry.get('kind') == 'm' and entry['id'] in selected_by_movie:
            video_file_id, version = selected_by_movie[entry['id']]
            entry['video_file_id'] = video_file_id
            if version:
                entry['version'] = version

    return entries


def get_playing_queue(
    ticket:dbi.dm.Ticket,
    shelf_id:int=None,
    show_id:int=None,
    show_season_id:int=None,
    tag_id:int=None,
    shuffle:bool=False,
    source:str=None,
    device_profile:str=None):
    if source == None:
        if show_id:
            source = f'show-{show_id}'
        elif show_season_id:
            source = f'show_season-{show_season_id}'
        elif tag_id:
            source = f'tag-{tag_id}'
        if shuffle:
            source += '-shuffle'
    else:
        if '-shuffle' in source:
            shuffle = True
        parsed_source = source.replace('-shuffle','')
        if 'show-' in parsed_source:
            show_id = int(parsed_source.replace('show-',''))
        elif 'show_season-' in parsed_source:
            show_season_id = int(parsed_source.replace('show_season-',''))
        elif 'tag-' in parsed_source:
            tag_id = int(parsed_source.replace('tag-',''))
    with dbi.session() as db:
        existing = (
            db.query(dbi.dm.PlayingQueue).filter(
                dbi.dm.PlayingQueue.client_device_user_id == ticket.cduid,
                dbi.dm.PlayingQueue.source == source
            ).first()
        )
        if existing:
            if existing.progress >= existing.length:
                delete_playing_queue(playing_queue_id=existing.id)
            else:
                existing.content = resolve_queue_video_files(
                    split_content(existing.content),
                    device_profile=device_profile,
                )
                return existing
        length = 0
        queue_content = ''
        if show_id or show_season_id:
            episodes = db_episode.get_show_episode_list(
                ticket=ticket, shelf_id=shelf_id, show_id=show_id,
                show_season_id=show_season_id, include_specials=bool(show_season_id),
            )
            queue_entries = insert_show_movies(ticket, episodes)
            if shuffle:
                movie_watch_counts = get_movie_watch_counts(
                    ticket, [entry.id for entry in queue_entries if entry.model_kind == "movie"]
                )
                random.shuffle(queue_entries)
                queue_entries.sort(key=lambda entry: get_watch_count(entry, movie_watch_counts))
            length = len(queue_entries)
            queue_content = ','.join(
                f'm-{entry.id}' if entry.model_kind == 'movie' else f'e-{entry.id}'
                for entry in queue_entries
            )
        elif tag_id:
            queue_entries = build_playlist_queue_entries(
                ticket=ticket,
                tag_id=tag_id,
                shelf_id=shelf_id,
                shuffle=shuffle,
            )
            items = [
                f'm-{entry.id}' if entry.model_kind == 'movie' else f'e-{entry.id}'
                for entry in queue_entries
            ]
            length = len(queue_entries)
            queue_content = ','.join(items)
        playing_queue = create_playing_queue(
            ticket=ticket,
            source=source,
            length=length,
            content=queue_content
        )
        playing_queue.content = resolve_queue_video_files(
            split_content(playing_queue.content),
            device_profile=device_profile,
        )
        return playing_queue
