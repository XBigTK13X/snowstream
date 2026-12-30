from types import SimpleNamespace
from unittest.mock import Mock

import message.handler.scan_shelf.shows_scan as shows
from log import log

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
    return shows.parse_show_info(file_path)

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
    scanner = shows.ShowsScanHandler(scope=scope, shelf=SimpleNamespace(id=2))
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
