"""Tests for /api/anime routes — param hygiene."""
import pytest
from sqlalchemy import event

from models import db, Anime, FanGenreVote, Genre, Rating, User


def test_exact_title_and_alias_outrank_higher_scoring_specials(client):
    from models import AnimeEdition, AnimeTitleAlias
    from routes.chatbot import _resolve_title

    main = Anime(title="Guimi Zhi Zhu", title_english="Lord of Mysteries", api_score=7)
    special = Anime(title="Lord of Mysteries Specials", api_score=9)
    db.session.add_all([main, special])
    db.session.flush()
    db.session.add(AnimeTitleAlias(anime_id=main.id, title="Alternate; Title"))
    db.session.add_all([AnimeEdition(anime_id=a.id, format="TV", franchise=main.id, start_here=a==main)
                        for a in (main, special)])
    db.session.commit()
    for text in ("Lord of Mysteries", "Lord of Mysteries!", "Alternate Title"):
        assert client.get("/api/anime", query_string={"search": text, "per_page": 1}).json["anime"][0]["id"] == main.id
        assert client.get("/api/search/autocomplete", query_string={"q": text}).json["results"][0]["id"] == main.id
        assert _resolve_title(text).id == main.id
    params = {"search": "Lord of Mysteries", "sort": "api_score"}
    assert client.get("/api/anime", query_string=params).json["anime"][0]["id"] == special.id
    params = {"search": "Lord of Mysteries Specials", "filter": "group"}
    assert client.get("/api/anime", query_string=params).json["anime"][0]["id"] == special.id


def test_top_negative_limit_clamped(client, app, auth_headers):
    _headers, user = auth_headers
    with app.app_context():
        a1 = Anime(title="A1", anilist_id=7001)
        a2 = Anime(title="A2", anilist_id=7002)
        db.session.add_all([a1, a2])
        db.session.commit()
        db.session.add_all([
            Rating(user_id=user.id, anime_id=a1.id, score=9),
            Rating(user_id=user.id, anime_id=a2.id, score=8),
        ])
        db.session.commit()

    r = client.get("/api/anime/top?limit=-5")
    assert r.status_code == 200
    # Negative limits must clamp to at least 1 row, never "no limit".
    assert len(r.get_json()["top_anime"]) == 1


def test_catalog_community_order_and_display_titles(client, app):
    user = User(username="rater", email="rater@example.com", password_hash="x")
    low = Anime(title="AAA", title_english="Zulu", api_score=10)
    high = Anime(title="ZZZ", title_english="alpha", api_score=1)
    tied = Anime(title="Beta")
    unrated = Anime(title="First by API", api_score=9)
    db.session.add_all([user, low, high, tied, unrated])
    db.session.flush()
    for anime, score in [(low, 2), (high, 9), (tied, 9)]:
        db.session.add(Rating(user_id=user.id, anime_id=anime.id, score=score))
    db.session.commit()

    def titles(query):
        return [a["title"] for a in client.get("/api/anime?" + query).get_json()["anime"]]

    assert titles("sort=community_score&per_page=2") == ["ZZZ", "Beta"]
    assert titles("sort=community_score&per_page=2&page=2") == ["AAA", "First by API"]
    assert titles("sort=community_score&order=asc") == ["AAA", "ZZZ", "Beta", "First by API"]
    assert titles("sort=title&order=asc") == ["ZZZ", "Beta", "First by API", "AAA"]
    page = client.get("/api/anime?page=-10&per_page=-3").get_json()
    assert (page["page"], page["per_page"], len(page["anime"])) == (1, 1, 1)


def test_catalog_matches_any_or_all_genres_across_sources_before_paginating(client, app):
    action, drama = Genre(name="Action"), Genre(name="Drama")
    both = Anime(title="A", official_genres=[action, drama])
    one = Anime(title="B", official_genres=[action])
    other = Anime(title="C", official_genres=[drama])
    hidden = Anime(title="D", official_genres=[action, drama, Genre(name="Ecchi")])
    voters = [User(username=f"r{i}", email=f"r{i}@example.test", password_hash="x") for i in range(2)]
    db.session.add_all([both, one, other, hidden, *voters])
    db.session.flush()
    for anime, who, tag in [
        (both, 0, "Slow Burn"), (both, 1, "Slow Burn"), (both, 0, "Thriller"),
        (other, 0, "Slow Burn"), (other, 1, "Slow Burn"), (hidden, 0, "Private tag"),
    ]:
        db.session.add(FanGenreVote(anime_id=anime.id, user_id=voters[who].id, genre_tag=tag))
    db.session.commit()

    def results(query):
        data = client.get("/api/anime?sort=title&order=asc&" + query).get_json()
        return [anime["title"] for anime in data["anime"]], data["total"]

    assert results("genre=Action&genre=Drama&per_page=2") == (["A", "B"], 3)
    assert results("genre=Action&genre=Drama&gmode=all") == (["A"], 1)
    assert results("genre=Action&fan_genre=Slow+Burn") == (["A", "B", "C"], 3)
    assert results("genre=Action&fan_genre=Slow+Burn&gmode=all") == (["A"], 1)
    assert results("fan_genre=Slow+Burn&fan_genre=Thriller&fan_genre=Thriller&gmode=all") == (["A"], 1)
    assert results("genre=Action&genre=Drama&gmode=all&include_nsfw=true") == (["A", "D"], 2)
    assert results("genre=Drama&fan_genre=Missing&gmode=all") == ([], 0)
    assert client.get("/api/anime/genres?catalog=true").get_json()["fan_tags"] == ["Slow Burn", "Thriller"]
    assert "Private tag" in client.get("/api/anime/genres?catalog=true&include_nsfw=true").get_json()["fan_tags"]


def test_available_catalog_genres_follow_visible_titles(client, app):
    action, ecchi, hentai, hidden, unused = [
        Genre(name=n) for n in ("Action", "Ecchi", "Hentai", "Drama", "Unused")
    ]
    db.session.add_all([
        Anime(title="Main", official_genres=[action]),
        Anime(title="Soft", official_genres=[ecchi]),
        Anime(title="Hard", official_genres=[hentai, hidden]), unused,
    ])
    db.session.commit()

    def names(query):
        return {g["name"] for g in client.get("/api/anime/genres?" + query).get_json()["all"]}

    assert names("catalog=true") == {"Action"}
    assert names("catalog=true&include_nsfw=true") == {"Action", "Ecchi"}
    assert "Unused" in names("")


@pytest.mark.parametrize(("route", "key"), [("/api/anime", "anime"), ("/api/search/full", "results")])
def test_catalog_page_batches_community_fields(client, app, route, key):
    first, second = [User(username=n, email=n + "@example.com", password_hash="x") for n in ("u1", "u2")]
    titles = [Anime(title=f"Show {n}", api_score=8) for n in range(24)]
    titles[0].official_genres.append(Genre(name="Action"))
    db.session.add_all([first, second, *titles])
    db.session.flush()
    aid = titles[0].id
    db.session.add_all([
        Rating(anime_id=aid, user_id=first.id, score=7),
        Rating(anime_id=aid, user_id=second.id, score=8),
        FanGenreVote(anime_id=aid, user_id=first.id, genre_tag="Mystery"),
        FanGenreVote(anime_id=aid, user_id=second.id, genre_tag="Mystery"),
        FanGenreVote(anime_id=aid, user_id=second.id, genre_tag="Comedy"),
    ])
    db.session.commit()
    queries = []

    def count_selects(conn, cursor, sql, params, context, executemany):
        if sql.lstrip().upper().startswith("SELECT"):
            queries.append(sql)

    engine = db.engine
    event.listen(engine, "before_cursor_execute", count_selects)
    try:
        data = client.get(route + "?per_page=24").get_json()[key]
    finally:
        event.remove(engine, "before_cursor_execute", count_selects)

    assert len(data) == 24
    assert len(queries) <= 6
    rated, unrated = data[:2]
    assert rated["rating_count"] == 2 and rated["community_score"] == 7.5
    assert rated["official_genres"][0]["name"] == "Action"
    assert rated["fan_genres"] == [
        {"genre": "Mystery", "votes": 2, "percentage": 100.0},
        {"genre": "Comedy", "votes": 1, "percentage": 50.0},
    ]
    assert unrated["rating_count"] == 0 and unrated["community_score"] is None
    assert unrated["fan_genres"] == []
