from database.operation.db_internal import dbi
import database.operation.movie as db_movie
import database.operation.show as db_show
import snow_media.nfo as nfo
import random
import re

def get_movie_playlist_list(ticket:dbi.dm.Ticket,found_tags:dict):
    if ticket.has_shelf_restrictions() and not ticket.shelf_ids:
        return found_tags
    shelf_join = ''
    shelf_filter = ''
    if ticket.has_shelf_restrictions():
        shelf_join = 'join movie_shelf on movie_shelf.movie_id = movie_tag.movie_id'
        shelf_filter = f'and movie_shelf.shelf_id in ({ticket.shelf_csv()})'
    with dbi.session() as db:
        movie_query = f'''
        select
            distinct on (tag.id)
            tag.id as tag_id,
            array_remove(array_agg(tag.name),NULL) as tag_name_list,
            array_remove(array_agg(image_file.thumbnail_web_path order by random()),NULL) as image_list
        from tag
            join movie_tag on movie_tag.tag_id = tag.id
            {shelf_join}
            join movie_image_file on movie_image_file.movie_id = movie_tag.movie_id
            join image_file on movie_image_file.image_file_id = image_file.id
        where
            tag.name ilike '%Playlist%'
            and image_file.kind = 'movie_main_feature_poster'
            {shelf_filter}
        group by
            tag.id
        '''

        cursor = db.execute(dbi.sql_text(movie_query))
        for row in cursor:
            if row.tag_id in found_tags:
                continue
            if not ticket.is_allowed(tag_id=row.tag_id):
                continue
            tag = {
                'id': row.tag_id,
                'name': row.tag_name_list[0].replace('Playlist:',''),
                'thumbnail_url': row.image_list[0],
                'model_kind': 'playlist'
            }
            found_tags[tag['id']] = tag

    return found_tags

def get_show_playlist_list(ticket:dbi.dm.Ticket,found_tags:dict):
    if ticket.has_shelf_restrictions() and not ticket.shelf_ids:
        return found_tags
    shelf_join = ''
    shelf_filter = ''
    if ticket.has_shelf_restrictions():
        shelf_join = 'join show_shelf on show_shelf.show_id = show_tag.show_id'
        shelf_filter = f'and show_shelf.shelf_id in ({ticket.shelf_csv()})'
    with dbi.session() as db:
        show_query = f'''
        select
            distinct on (tag.id)
            tag.id as tag_id,
            array_remove(array_agg(tag.name),NULL) as tag_name_list,
            array_remove(array_agg(image_file.thumbnail_web_path order by random()),NULL) as image_list
        from tag
            join show_tag on show_tag.tag_id = tag.id
            {shelf_join}
            join show_image_file on show_image_file.show_id = show_tag.show_id
            join image_file on show_image_file.image_file_id = image_file.id
        where
            tag.name ilike '%Playlist%'
            and image_file.kind = 'show_poster'
            {shelf_filter}
        group by
            tag.id
        '''

        cursor = db.execute(dbi.sql_text(show_query))
        for row in cursor:
            if row.tag_id in found_tags:
                # This makes it so that is a tag has movies and shows
                # Sometimes the show will be chosen for displaying a poster
                if random.choice([True,False]):
                    continue
            if not ticket.is_allowed(tag_id=row.tag_id):
                continue
            tag = {
                'id': row.tag_id,
                'name': row.tag_name_list[0].replace('Playlist:',''),
                'thumbnail_url': row.image_list[0],
                'model_kind': 'playlist'
            }
            found_tags[tag['id']] = tag
    return found_tags


def get_playlist_list(ticket:dbi.dm.Ticket):
    found_tags = get_movie_playlist_list(ticket=ticket,found_tags={})
    found_tags = get_show_playlist_list(ticket=ticket,found_tags=found_tags)
    if not found_tags:
        return []
    tags = sorted(found_tags.values(),key=lambda xx:xx['name'])
    return tags

def parse_release_date_parts(raw_date):
    if not raw_date:
        return None
    if isinstance(raw_date, list):
        raw_date = raw_date[0] if raw_date else None
    if not raw_date:
        return None
    text = str(raw_date).strip()
    date_match = re.match(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if date_match:
        return (int(date_match.group(1)), int(date_match.group(2)), int(date_match.group(3)))
    month_match = re.match(r"^(\d{4})[-/.](\d{1,2})$", text)
    if month_match:
        return (int(month_match.group(1)), int(month_match.group(2)), 0)
    year_match = re.match(r"^(\d{4})$", text)
    if year_match:
        return (int(year_match.group(1)), 0, 0)
    return None

def get_item_release_date_parts(item):
    metadata_files = getattr(item, "metadata_files", None) or []
    ordered_metadata = sorted(
        metadata_files,
        key=lambda metadata_file: metadata_file.id or 0,
    )
    for metadata_file in ordered_metadata:
        if "extra" in (getattr(metadata_file, "kind", None) or ""):
            continue
        xml_content = getattr(metadata_file, "xml_content", None)
        if not xml_content:
            continue
        try:
            nfo_dict = nfo.nfo_xml_to_dict(xml=xml_content, step_into_root=True)
        except Exception:
            continue
        if not isinstance(nfo_dict, dict):
            continue
        for field_name in ("releasedate", "premiered"):
            date_parts = parse_release_date_parts(nfo_dict.get(field_name))
            if date_parts:
                return date_parts
    release_year = getattr(item, "release_year", None)
    return (int(release_year) if release_year else 0, 0, 0)

def get_playlist_sort_key(item):
    year, month, day = get_item_release_date_parts(item)
    return (
        year,
        month,
        day,
        (getattr(item, "name", None) or "").lower(),
        getattr(item, "id", None) or 0,
    )

def get_playlist_by_tag_id(ticket:dbi.dm.Ticket, tag_id:int):
    if not ticket.is_allowed(tag_id=tag_id):
        return []
    with dbi.session() as db:
        movies = db_movie.get_movie_list_by_tag_id(ticket=ticket, tag_id=tag_id)
        if not movies:
            movies = []
        shows = db_show.get_show_list_by_tag_id(ticket=ticket, tag_id=tag_id)
        if not shows:
            shows = []
        return sorted(movies + shows, key=get_playlist_sort_key)


def get_playlist_watched(ticket: dbi.dm.Ticket, tag_id: int):
    if not ticket.is_allowed(tag_id=tag_id):
        return False
    movies = db_movie.get_movie_list_by_tag_id(ticket=ticket, tag_id=tag_id)
    shows = db_show.get_show_list_by_tag_id(ticket=ticket, tag_id=tag_id)
    if not movies and not shows:
        return False
    if movies:
        movie_ids = [movie.id for movie in movies]
        with dbi.session() as db:
            watched_count = (
                db.query(dbi.func.count(dbi.func.distinct(dbi.dm.Watched.movie_id)))
                .filter(
                    dbi.dm.Watched.client_device_user_id.in_(ticket.watch_group),
                    dbi.dm.Watched.movie_id.in_(movie_ids),
                )
                .scalar()
            )
            if watched_count != len(movie_ids):
                return False
    for show in shows:
        if not db_show.get_show_watched(ticket=ticket, show_id=show.id):
            return False
    return True


def set_playlist_watched(ticket: dbi.dm.Ticket, tag_id: int, is_watched: bool = True):
    if not ticket.is_allowed(tag_id=tag_id):
        return False
    movies = db_movie.get_movie_list_by_tag_id(ticket=ticket, tag_id=tag_id)
    shows = db_show.get_show_list_by_tag_id(ticket=ticket, tag_id=tag_id)
    if not movies and not shows:
        return False
    if movies:
        movie_ids = [movie.id for movie in movies]
        with dbi.session() as db:
            db.query(dbi.dm.Watched).filter(
                dbi.dm.Watched.client_device_user_id.in_(ticket.watch_group),
                dbi.dm.Watched.movie_id.in_(movie_ids),
            ).delete(synchronize_session=False)
            db.query(dbi.dm.WatchProgress).filter(
                dbi.dm.WatchProgress.client_device_user_id.in_(ticket.watch_group),
                dbi.dm.WatchProgress.movie_id.in_(movie_ids),
            ).delete(synchronize_session=False)
            db.commit()
            if is_watched:
                movies_watched = [
                    {"client_device_user_id": ticket.cduid, "movie_id": movie_id}
                    for movie_id in movie_ids
                ]
                db.bulk_insert_mappings(dbi.dm.Watched, movies_watched)
                db.commit()
    for show in shows:
        db_show.set_show_watched(ticket=ticket, show_id=show.id, is_watched=is_watched)
    return is_watched
