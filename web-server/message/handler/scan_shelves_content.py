import os

from db import db

from message.child_job import create_child_job
from message.job_media_scope import JobMediaScope

from message.handler.scan_shelf.movies_scan import MoviesScanHandler
from message.handler.scan_shelf.show_movies_scan import is_show_movie_directory
from message.handler.scan_shelf.shows_scan import ShowsScanHandler
from message.handler.scan_shelf.keepsakes_scan import KeepsakesScanHandler

shelf_handlers = {
    "Movies": MoviesScanHandler,
    "Shows": ShowsScanHandler,
    "Keepsakes": KeepsakesScanHandler
}

def handle(scope:JobMediaScope):
    db.op.update_job(job_id=scope.job_id,message=f"[WORKER] Handling a scan_shelves_content job")

    shelves = []
    target_directory = None
    ticket = db.Ticket(ignore_watch_group=True)
    is_show = False
    if scope.is_unscoped():
        shelves = db.op.get_shelf_list()
    else:
        if scope.is_shelf():
            shelves = [db.op.get_shelf_by_id(shelf_id=scope.target_id)]
        elif scope.is_directory():
            shelf = db.op.get_shelf_for_directory(directory=scope.target_directory, ticket=ticket)
            if not shelf:
                db.op.update_job(job_id=scope.job_id, message=f"No shelf contains {scope.target_directory}")
                return False
            shelves = [shelf]
            is_show = shelf.kind == 'Shows'
            target_directory = scope.target_directory
        elif scope.is_movie():
            movie = db.op.get_movie_by_id(ticket=ticket,movie_id=scope.target_id)
            target_directory = movie.directory
            shelves = [movie.shelf]
        elif scope.is_show():
            show = db.op.get_show_by_id(ticket=ticket, show_id=scope.target_id)
            target_directory = show.directory
            shelves = [show.shelf]
        elif scope.is_season():
            show_season = db.op.get_show_season_by_id(ticket=ticket, season_id=scope.target_id)
            target_directory = show_season.directory
            shelves = [show_season.show.shelf]
        elif scope.is_episode():
            show_episode = db.op.get_show_episode_by_id(ticket=ticket, episode_id=scope.target_id)
            target_directory = show_episode.season.directory
            shelves = [show_episode.season.show.shelf]

    if scope.target_directory:
        target_directory = scope.target_directory

    results = {}
    handlers = []
    for shelf in shelves:
        if target_directory:
            shelf_path = os.path.abspath(shelf.local_path)
            if os.path.commonpath((shelf_path, os.path.abspath(target_directory))) != shelf_path:
                continue
        db.op.update_job(job_id=scope.job_id,message=f"Scanning content for shelf [{shelf.name}->{shelf.kind}]")
        handler = shelf_handlers[shelf.kind](scope=scope, shelf=shelf, target_directory=target_directory)

        if not handler.get_files_in_directory():
            results[shelf.name] = False
            continue
        if not handler.ingest_videos():
            results[shelf.name] = False
            continue
        if not handler.ingest_images():
            results[shelf.name] = False
            continue
        if not handler.ingest_metadata():
            results[shelf.name] = False
            continue
        handlers.append(handler)
        results[shelf.name] = True

    db.op.update_job(job_id=scope.job_id,message="Checking if all scan_shelves_content job tasks were successful")
    for key, val in results.items():
        if not val:
            return False

    db.op.update_job(job_id=scope.job_id,message="Finished walking the files on disk for shelves. Add found files to database.")
    for handler in handlers:
        db.op.update_job(job_id=scope.job_id,message=f"Organizing [{handler.shelf.name} -> {handler.shelf.kind}] files into the library")
        handler.organize()

    if (
        (scope.is_directory() or scope.is_show())
        and scope.target_directory
        and any(is_show_movie_directory(scope.target_directory, handler.shelf) for handler in handlers)
    ):
        create_child_job(name='identify_unknown_media', payload={
            'target_kind': 'show' if scope.is_show() else 'directory',
            'target_id': scope.target_id if scope.is_show() else None,
            'target_directory': scope.target_directory,
            'metadata_source': scope.metadata_source,
            'skip_existing': scope.skip_existing is not False,
            'is_subjob': True,
        })
        return True

    if scope.spawn_subjob and scope.spawn_subjob == 'update_media_files':
        input = {
            'skip_existing': True,
            'update_images': True,
            'update_metadata': True,
            'metadata_id': scope.metadata_id
        }
        if is_show:
            show = db.op.get_show_by_directory(directory=scope.target_directory)
            if not show:
                db.op.update_job(job_id=scope.job_id, message=f"Unable to find a show for directory {scope.target_directory}")
                return False
            input['target_kind'] = 'show'
            input['target_id'] = show.id
            if scope.season_directories:
                input['season_orders'] = scope.season_orders or sorted({
                    info['season']
                    for handler in handlers
                    if handler.shelf.kind == 'Shows'
                    for info in handler.file_info_lookup['video']
                })
        else:
            movie = (
                db.op.get_movie_by_id(ticket=ticket, movie_id=scope.target_id)
                if scope.is_movie()
                else db.op.get_movie_by_directory(directory=scope.target_directory)
            )
            if not movie:
                db.op.update_job(job_id=scope.job_id, message=f"Unable to find a movie for directory {scope.target_directory}")
                return False
            input['target_kind'] = 'movie'
            input['target_id'] = movie.id
        create_child_job(name='update_media_files',payload=input)

    return True
