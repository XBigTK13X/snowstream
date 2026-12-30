from types import SimpleNamespace

import database.operation.show_movie as show_movie


def make_episode(episode_id, season, start, end=None):
    return SimpleNamespace(
        id=episode_id,
        model_kind="show_episode",
        season=SimpleNamespace(season_order_counter=season, show=SimpleNamespace(id=1)),
        episode_order_counter=start,
        episode_end_order_counter=end,
    )


def make_movie(movie_id, season, episode):
    return SimpleNamespace(id=movie_id, model_kind="movie", after_season=season, after_episode=episode)


def test_show_movie_placement(monkeypatch):
    special = make_episode(1, 0, 2)
    multipart = make_episode(2, 1, 3, 4)
    following_episode = make_episode(3, 1, 5)
    movies = [
        make_movie(1, 1, 4),
        make_movie(2, 1, 4),
        make_movie(3, 0, 2),
        make_movie(4, None, None),
        make_movie(5, 1, 9),
    ]
    monkeypatch.setattr(show_movie, "get_show_movies", lambda ticket, show_id: movies)

    assert show_movie.insert_show_movies(None, [special, multipart, following_episode]) == [
        special, movies[2], multipart, movies[0], movies[1], following_episode
    ]


def test_hidden_show_has_no_movies(monkeypatch):
    monkeypatch.setattr(show_movie.db_show, "get_show_by_id", lambda **kwargs: None)
    assert show_movie.get_show_movies(None, 1) == []
