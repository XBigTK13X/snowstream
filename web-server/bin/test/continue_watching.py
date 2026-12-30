from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

import database.operation.continue_watching as continue_watching


@pytest.mark.parametrize(
    "next_episode_position, watched_movie_ids, movie_in_progress, expected_kind, expected_id",
    [
        ((1, 1), [], False, "new_shows", 1),
        ((1, 3), [], False, "next_episodes", 3),
        ((1, 5), [], False, "next_episodes", 10),
        ((1, 5), [], True, "in_progress", 10),
        ((1, 5), [10], False, "next_episodes", 5),
        ((2, 1), [10], False, "new_seasons", 6),
        (None, [], False, "next_episodes", 10),
        (None, [10], False, "new_seasons", 11),
        (None, [10, 11], False, None, None),
    ],
)
def test_show_movies_follow_regular_episodes(
    monkeypatch, next_episode_position, watched_movie_ids, movie_in_progress,
    expected_kind, expected_id,
):
    show = SimpleNamespace(id=20)
    episodes = {
        (1, 1): SimpleNamespace(id=1, episode_order_counter=1),
        (1, 3): SimpleNamespace(id=3, episode_order_counter=3, episode_end_order_counter=4),
        (1, 5): SimpleNamespace(id=5, episode_order_counter=5),
        (2, 1): SimpleNamespace(id=6, episode_order_counter=1),
    }
    for position, episode in episodes.items():
        episode.season = SimpleNamespace(show=show, season_order_counter=position[0])
        episode.model_kind = "show_episode"

    placed_movie = SimpleNamespace(
        id=10, show_id=show.id, model_kind="movie", after_season=1, after_episode=4,
    )
    finale = SimpleNamespace(
        id=11, show_id=show.id, model_kind="movie", after_season=None, after_episode=None,
    )
    special = SimpleNamespace(season=SimpleNamespace(show=show, season_order_counter=0))
    shelf = SimpleNamespace(id=30, kind="Shows")
    ticket = SimpleNamespace(watch_group=[40])

    session = MagicMock()
    monkeypatch.setattr(continue_watching.dbi, "session", session)
    query = session.return_value.__enter__.return_value.query.return_value
    query.filter.return_value.options.return_value.all.return_value = (
        [SimpleNamespace(movie=placed_movie, updated_at=1)] if movie_in_progress else []
    )
    query.filter.return_value.options.return_value.order_by.return_value.all.return_value = [
        SimpleNamespace(show_episode=special),
    ]
    monkeypatch.setattr(continue_watching.dbi.dm, "set_primary_images", lambda movie: movie)
    monkeypatch.setattr(continue_watching.db_shelf, "get_shelf_list", Mock(return_value=[shelf]))
    next_episode = episodes.get(next_episode_position)
    get_episodes = Mock(side_effect=[[episodes[1, 1]], [next_episode] if next_episode else []])
    monkeypatch.setattr(continue_watching.db_episode, "get_show_episode_list", get_episodes)
    get_movies = Mock(return_value=[
        movie for movie in [finale, placed_movie] if movie.id not in watched_movie_ids
    ])
    monkeypatch.setattr(continue_watching.db_movie, "get_movie_list", get_movies)

    results = continue_watching.get_continue_watching_list(ticket)

    expected = [] if expected_kind is None else [(expected_kind, expected_id)]
    assert [(group["kind"], item.id) for group in results for item in group["items"]] == expected
    if expected_id in (placed_movie.id, finale.id):
        assert results[0]["items"][0].model_kind == "movie"
    assert all(not request.kwargs["include_specials"] for request in get_episodes.call_args_list)
    get_movies.assert_called_once_with(
        ticket=ticket, shelf_id=shelf.id, only_show_movies=True, only_unwatched=True, load_files=False,
    )
