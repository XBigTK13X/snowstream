from types import SimpleNamespace
from unittest.mock import Mock, call

import database.operation.shelf as shelves
import message.handler.identify_unknown_media as identify
import message.handler.scan_shelves_content as scan
import message.handler.scan_shelf.shows_scan as shows
from log import log
from message.job_media_scope import JobMediaScope

def test_copy_paste_regex():
    log.info('')
    log.info('Show')
    log.info(shows.SHOW_REGEX.pattern)
    log.info('Season')
    log.info(shows.SHOW_SEASON_REGEX.pattern)
    log.info('Episode')
    log.info(shows.SHOW_EPISODE_REGEX.pattern)
    assert True

def get_show_info(file_path:str):
    shelf_directory = "/library/shows" if file_path.startswith("/library/shows/") else "/mnt/j-media/tv"
    shelf = SimpleNamespace(kind="Shows", local_path=shelf_directory)
    return shows.parse_show_info(file_path, shelf)

def test_show():
    info = get_show_info('/mnt/j-media/tv/anime/precure/Delicious Party♡Pretty Cure/folder.jpg')
    assert info != None
    assert info['asset_scope'] == shows.AssetScope.SHOW

def test_show_metadata():
    info = get_show_info('/mnt/j-media/tv/anime/precure/Delicious Party♡Pretty Cure/metadata/folder.jpg')
    assert info != None
    assert info['asset_scope'] == shows.AssetScope.SHOW

def test_singlepart_episode():
    info = get_show_info('/mnt/j-media/tv/cartoon/a/Aaahh!!! Real Monsters/Season 1/S01E001 - The Switching Hour.mkv')
    assert info != None
    assert info['episode_start'] == 1

def test_multipart_episode():
    info = get_show_info('/mnt/j-media/tv/cartoon/a/Aaahh!!! Real Monsters/Season 3/S03E001-E002 - Festival of the Festering Moon + Simon\'s Big Score.mkv')
    assert info != None
    assert info['asset_scope'] == shows.AssetScope.EPISODE
    assert info['episode_start'] == 1
    assert info['episode_end'] == 2
    assert info['title'] == "Festival of the Festering Moon + Simon's Big Score"

def test_multiformat_episode():
    info = get_show_info('/mnt/j-media/tv/cartoon/f/Futurama/Season 2/S02E001 - A Flight to Remember - [Raw].mkv')
    assert info != None
    assert info['season'] == 2
    assert info['episode_start'] == 1

def test_region_episode():
    info = get_show_info('/mnt/j-media/tv/live-action/h/Heartland (2007) (CA)/Season 15/001 - Moving Toward the Light.mkv')
    assert info != None
    assert info['episode_start'] == 1
    assert info['season'] == 15

def test_multiepisode_no_second_e():
    info = get_show_info('/mnt/j-media/tv/cartoon/t/The Fairly OddParents/Season 7/S07E005-06 - Birthday Bashed + Momnipresent - SDTV.mkv')
    assert info != None
    assert info['episode_start'] == 5
    assert info['episode_end'] == 6

def test_broken_prod_file_1():
    info = get_show_info('/mnt/j-media/tv/cartoon/r/Rocket Power/Season 3/S03E034-35 - Merv Links to Otto + Big Air.mkv')
    assert info != None
    assert info['episode_start'] == 34
    assert info['episode_end'] == 35
    assert info['season'] == 3

def test_show_name_in_epsiode():
    info = get_show_info('/mnt/j-media/tv/cartoon/m/My Little Pony - Friendship Is Magic/Season 6/My Little Pony - Friendship Is Magic - S06E04 - On Your Marks.mkv')
    assert info != None
    assert info['episode_start'] == 4
    assert info['season'] == 6

def test_broken_prod_file_2():
    info = get_show_info('/mnt/j-media/tv/anime/t/Toradora!/Season 1/S01E004 .mkv')
    assert info != None
    assert info['episode_start'] == 4
    assert info['season'] == 1

def test_no_season_folder():
    info = get_show_info('/mnt/j-media/tv/live-action/c/Comedy Central Presents/S03E014 - Lewis Black.mkv')
    assert info != None
    assert info['episode_start'] == 14
    assert info['season'] == 3

def test_bluray_rip():
    info = get_show_info('/mnt/j-media/tv/live-action/t/The 10th Kingdom/Season 1/S01E009-10 - Part 9 + Part 10 - Bluray-1080p.mkv')
    assert info != None
    assert info['season'] == 1
    assert info['episode_start'] == 9
    assert info['episode_end'] == 10

def test_hyphenated_directory():
    info = get_show_info('/mnt/j-media/tv/anime/gundam/Mobile Suit Gundam 0080 - War in the Pocket/Season 1/S01E001 - How Many Miles to the Battlefield.mkv')
    assert info != None
    assert info['season'] == 1
    assert info['episode_start'] == 1
    assert info['show_name'] == 'Mobile Suit Gundam 0080 - War in the Pocket'

def test_number_directory():
    info = get_show_info('/mnt/j-media/tv/anime/[number]/86 - Eighty Six/Season 1/S01E001 - Undertaker.mkv')
    assert info != None
    assert info['season'] == 1
    assert info['episode_start'] == 1
    assert info['show_name'] == '86 - Eighty Six'


def test_show_movie_and_sidecars():
    movie_directory = "/library/shows/Example Show/Movie"
    video_path = f"{movie_directory}/S02E013 - Example Film (2024) - [Web] WEBDL-1080p.mkv"
    metadata_path = f"{movie_directory}/S02E013 - Example Film (2024).nfo"
    image_path = f"{movie_directory}/metadata/Example Film (2024)-poster.jpg"
    for extension_kind, path, expected_kind in (
        ("video", video_path, "movie_main_feature"),
        ("metadata", metadata_path, "movie_main_feature_info"),
        ("image", image_path, "movie_main_feature_poster"),
    ):
        info = get_show_info(path)
        assert info["show_name"] == "Example Show"
        assert info["show_directory"] == "/library/shows/Example Show"
        assert info["directory"] == movie_directory
        assert info["movie_name"] == "Example Film"
        assert info["movie_year"] == 2024
        assert shows.identify_show_file_kind(extension_kind, info, path) == expected_kind

    video = get_show_info(video_path)
    assert (video["after_season"], video["after_episode"]) == (2, 13)


def test_show_movie_placement_is_optional():
    directory = "/library/shows/Example Show/Movie"
    film = get_show_info(f"{directory}/Example Film (2024).mkv")
    special = get_show_info(f"{directory}/S00E004 - Example Special (2025).mkv")
    assert (film["after_season"], film["after_episode"]) == (None, None)
    assert (special["after_season"], special["after_episode"]) == (0, 4)
    assert get_show_info(f"{directory}/S01E003 - Missing Release Year.mkv") is None


def test_scan_links_show_movies_to_movie_records(monkeypatch):
    directory = "/library/shows/Example Show/Movie"
    operations = Mock()
    operations.get_show_by_name.return_value = SimpleNamespace(
        id=10, directory="/library/shows/Example Show", remote_metadata_id=None
    )
    operations.get_or_create_video_file.return_value.id = 11
    operations.get_or_create_metadata_file.return_value.id = 12
    operations.upsert_show_movie.return_value.id = 13
    operations.get_movie_video_file.return_value = None
    operations.get_movie_metadata_file.return_value = None
    monkeypatch.setattr(shows.db, "op", operations)
    monkeypatch.setattr(shows.snow_media.nfo, "nfo_path_to_dict", lambda path: {"tmdbid": "14"})

    scope = SimpleNamespace(job_id=1, season_directories=None, metadata_id=None, is_movie=lambda: False)
    shelf = SimpleNamespace(id=2, kind="Shows", local_path="/library/shows")
    scanner = shows.ShowsScanHandler(scope=scope, shelf=shelf)
    scanner.file_lookup["video"] = [f"{directory}/S01E003 - Example Film (2024).mkv"]
    scanner.file_lookup["metadata"] = [f"{directory}/Example Film (2024).nfo"]
    assert scanner.ingest_videos()
    assert scanner.ingest_metadata()
    scanner.organize()

    operations.upsert_show_movie.assert_called_once_with(
        show_id=10, shelf_id=2, name="Example Film", release_year=2024, directory=directory,
        after_season=1, after_episode=3, update_placement=True,
    )
    operations.create_movie_video_file.assert_called_once_with(movie_id=13, video_file_id=11)
    operations.create_movie_metadata_file.assert_called_once_with(movie_id=13, metadata_file_id=12)
    operations.update_movie_remote_metadata_id.assert_called_once_with(
        movie_id=13, remote_metadata_id=14, remote_metadata_source="themoviedb"
    )
    operations.create_show_episode.assert_not_called()


def test_movie_folder_scan_identifies_each_film_as_a_movie(monkeypatch):
    show_directory = "/library/shows/Example Show"
    movie_directory = f"{show_directory}/Movie"
    shelf = SimpleNamespace(id=2, kind="Shows", name="Shows", local_path="/library/shows")
    show = SimpleNamespace(id=10, directory=show_directory, remote_metadata_id=None)
    first_movie = SimpleNamespace(
        id=13, directory=movie_directory, name="First Film", release_year=2024,
    )
    second_movie = SimpleNamespace(
        id=14, directory=movie_directory, name="Second Film", release_year=2025,
    )
    operations = Mock()
    operations.get_shelf_for_directory.return_value = shelf
    operations.get_show_by_name.return_value = show
    operations.upsert_show_movie.side_effect = [first_movie, second_movie]
    operations.get_movie_video_file.return_value = None
    operations.get_unknown_movie_list.return_value = [first_movie, second_movie]
    monkeypatch.setattr(shows.db, "op", operations)
    monkeypatch.setattr(shows.os, "walk", Mock(return_value=[(movie_directory, [], [
        "S01E003 - First Film (2024).mkv", "Second Film (2025).mkv",
    ])]))
    scan_child_job = Mock()
    monkeypatch.setattr(scan, "create_child_job", scan_child_job)

    assert scan.handle(JobMediaScope(1, {
        "target_kind": "directory",
        "target_directory": movie_directory,
        "metadata_id": 99,
        "spawn_subjob": "update_media_files",
    }))
    scan_child_job.assert_called_once()
    assert scan_child_job.call_args.kwargs["name"] == "identify_unknown_media"
    operations.create_show_episode.assert_not_called()
    operations.update_show_remote_metadata_id.assert_not_called()
    operations.update_movie_remote_metadata_id.assert_not_called()

    movie_provider = Mock()
    movie_provider.identify.side_effect = [
        [{"name": "First Film", "remote_id": 101, "remote_id_source": "themoviedb"}],
        [{"name": "Second Film", "remote_id": 102, "remote_id_source": "themoviedb"}],
    ]
    identify_child_job = Mock()
    monkeypatch.setattr(identify, "create_child_job", identify_child_job)
    monkeypatch.setattr(JobMediaScope, "get_movie_media_provider", Mock(return_value=movie_provider))
    show_provider = Mock()
    monkeypatch.setattr(JobMediaScope, "get_show_media_provider", show_provider)

    assert identify.handle(JobMediaScope(2, scan_child_job.call_args.kwargs["payload"]))
    operations.get_unknown_movie_list.assert_called_once_with(
        shelf_id=2, show_id=None, show_movie_directory=movie_directory,
    )
    assert movie_provider.identify.call_args_list == [
        call(kind="Movie", query="First Film", year=2024),
        call(kind="Movie", query="Second Film", year=2025),
    ]
    assert [
        (job.kwargs["name"], job.kwargs["payload"]["target_kind"],
         job.kwargs["payload"]["target_id"], job.kwargs["payload"]["metadata_id"])
        for job in identify_child_job.call_args_list
    ] == [("update_media_files", "movie", 13, 101), ("update_media_files", "movie", 14, 102)]
    show_provider.assert_not_called()


def test_movies_shelf_named_movie_uses_standalone_movie_scanner(monkeypatch):
    shelf_root = "/library/Movie"
    film_directory = f"{shelf_root}/First Film (2024)"
    show_shelf = SimpleNamespace(id=1, kind="Shows", name="Shows", local_path="/library")
    movie_shelf = SimpleNamespace(id=2, kind="Movies", name="Movie", local_path=f"{shelf_root}/")
    movie = SimpleNamespace(id=13, directory=film_directory, remote_metadata_id=None)
    operations = Mock()
    operations.get_shelf_for_directory.side_effect = shelves.get_shelf_for_directory
    operations.get_movie_by_name_and_year.return_value = movie
    operations.get_movie_video_file.return_value = None
    monkeypatch.setattr(shelves, "get_shelf_list", Mock(return_value=[show_shelf, movie_shelf]))
    monkeypatch.setattr(scan.db, "op", operations)
    monkeypatch.setattr(shows.os, "walk", Mock(return_value=[
        (film_directory, [], ["First Film (2024).mkv"]),
    ]))
    scan_child_job = Mock()
    monkeypatch.setattr(scan, "create_child_job", scan_child_job)

    scope = JobMediaScope(1, {"target_kind": "directory", "target_directory": shelf_root})
    assert scan.handle(scope)
    operations.get_movie_by_name_and_year.assert_called_once_with(name="First Film", release_year="2024")
    operations.create_movie_video_file.assert_called_once()
    operations.upsert_show_movie.assert_not_called()
    scan_child_job.assert_not_called()

    assert identify.handle(scope)
    operations.get_unknown_movie_list.assert_not_called()


def test_movie_named_show_directly_under_shows_shelf_uses_episode_parser():
    info = get_show_info("/library/shows/Movie/S01E003 - Pilot (2024).mkv")
    assert info["show_name"] == "Movie"
    assert info["asset_scope"] == shows.AssetScope.EPISODE
