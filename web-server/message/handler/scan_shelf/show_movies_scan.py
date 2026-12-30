import os
import re
from pathlib import Path

from db import db
from message.handler.scan_shelf.movies_scan import MoviesScanHandler


SHOW_MOVIE_FILENAME = re.compile(
    r"(?:S(?P<season>\d{1,6})E(?P<episode>\d{1,6}) - )?"
    r"(?P<title>.+) \((?P<year>\d{4,5})\)(?=$|[ .-])",
    re.IGNORECASE,
)


def is_show_movie_directory(directory, shelf):
    if shelf is None or shelf.kind != "Shows":
        return False
    path = Path(os.path.abspath(directory))
    shelf_path = Path(os.path.abspath(shelf.local_path))
    return (
        path.name.lower() == "movie"
        and path.parent != shelf_path
        and path.parent.is_relative_to(shelf_path)
    )


def get_show_movie_directory(file_path, shelf):
    parent = Path(file_path).parent
    if parent.name.lower() == "metadata":
        parent = parent.parent
    if is_show_movie_directory(parent, shelf):
        return parent
    return None


def parse_show_movie_info(file_path, movie_directory):
    asset_name = Path(file_path).name
    match = SHOW_MOVIE_FILENAME.match(Path(file_path).stem)
    if not match:
        return None
    return {
        "show_name": movie_directory.parent.name,
        "show_directory": movie_directory.parent.as_posix(),
        "directory": movie_directory.as_posix(),
        "asset_name": asset_name[match.end():].lower(),
        "movie_name": match["title"],
        "movie_year": int(match["year"]),
        "after_season": int(match["season"]) if match["season"] is not None else None,
        "after_episode": int(match["episode"]) if match["episode"] is not None else None,
    }


class ShowMoviesScanHandler(MoviesScanHandler):
    def __init__(self, scope, shelf, get_or_create_show):
        super().__init__(scope=scope, shelf=shelf)
        self.get_or_create_show = get_or_create_show

    def get_or_create_movie(self, info):
        _, show_id = self.get_or_create_show(
            {"show_name": info["show_name"], "directory": info["show_directory"]}
        )
        movie_key = (show_id, info["movie_name"], info["movie_year"])
        if movie_key not in self.batch_lookup:
            self.batch_lookup[movie_key] = db.op.upsert_show_movie(
                show_id=show_id,
                shelf_id=self.shelf.id,
                name=info["movie_name"],
                release_year=info["movie_year"],
                directory=info["directory"],
                after_season=info["after_season"],
                after_episode=info["after_episode"],
                update_placement=info["kind"] == "movie_main_feature",
            )
        movie = self.batch_lookup[movie_key]
        if (
            self.scope.is_movie()
            and self.scope.target_id == movie.id
            and self.scope.metadata_id
            and not movie.remote_metadata_id
        ):
            db.op.update_movie_remote_metadata_id(
                movie_id=movie.id,
                remote_metadata_id=self.scope.metadata_id,
                remote_metadata_source=self.scope.metadata_source or "themoviedb",
            )
        return movie_key, movie
