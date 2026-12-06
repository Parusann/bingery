"""Tests for /api/search — NSFW policy + param hygiene."""
from models import db, Anime, Genre


def _genre(name):
    g = db.session.query(Genre).filter_by(name=name).first()
    if not g:
        g = Genre(name=name, category="standard")
        db.session.add(g)
        db.session.flush()
    return g


def _seed(app):
    with app.app_context():
        safe = Anime(title="Steins;Gate", anilist_id=11001, api_score=9.0)
        safe2 = Anime(title="Steins;Zero", anilist_id=11004, api_score=8.8)
        hentai = Anime(title="Steins;Hidden", anilist_id=11002, api_score=9.5)
        ecchi = Anime(title="Steins;Cheeky", anilist_id=11003, api_score=8.5)
        hentai.official_genres.append(_genre("Hentai"))
        ecchi.official_genres.append(_genre("Ecchi"))
        db.session.add_all([safe, safe2, hentai, ecchi])
        db.session.commit()


def test_autocomplete_applies_nsfw_policy(client, app):
    _seed(app)
    r = client.get("/api/search/autocomplete?q=stein")
    titles = [x["title"] for x in r.get_json()["results"]]
    assert "Steins;Gate" in titles
    assert "Steins;Hidden" not in titles  # hard-blocked, always
    assert "Steins;Cheeky" not in titles  # soft-blocked by default


def test_autocomplete_opt_in_reveals_soft_blocked_only(client, app):
    _seed(app)
    r = client.get("/api/search/autocomplete?q=stein&include_nsfw=true")
    titles = [x["title"] for x in r.get_json()["results"]]
    assert "Steins;Cheeky" in titles
    assert "Steins;Hidden" not in titles  # hard block survives opt-in


def test_full_search_applies_nsfw_policy_even_with_opt_in(client, app):
    _seed(app)
    r = client.get("/api/search/full?q=stein&include_nsfw=true")
    titles = [x["title"] for x in r.get_json()["results"]]
    assert "Steins;Gate" in titles
    assert "Steins;Cheeky" in titles
    assert "Steins;Hidden" not in titles


def test_autocomplete_negative_limit_clamped(client, app):
    _seed(app)
    r = client.get("/api/search/autocomplete?q=stein&limit=-3")
    assert r.status_code == 200
    # Negative limits must clamp to at least 1 row, never "no limit".
    assert len(r.get_json()["results"]) == 1


def test_literal_punctuation_matches_same_title_across_search_routes(client, app):
    db.session.add_all([Anime(title="100%_Power"), Anime(title="10000 Power")])
    db.session.commit()
    for path, parameter, key in [
        ("/api/anime", "search", "anime"),
        ("/api/search/autocomplete", "q", "results"),
        ("/api/search/full", "q", "results"),
    ]:
        response = client.get(path, query_string={parameter: "%_"})
        assert [a["title"] for a in response.get_json()[key]] == ["100%_Power"]


def test_catalog_pagination_preserves_totals_at_each_boundary(client, app):
    db.session.add_all(Anime(title=f"Paging title {n}") for n in range(3))
    db.session.commit()
    for path, parameter, key in [("/api/anime", "search", "anime"), ("/api/search/full", "q", "results")]:
        for page, size, total, pages in [(1, 2, 3, 2), (2, 2, 3, 2), (3, 2, 3, 2), (1, 5, 3, 1)]:
            data = client.get(path, query_string={parameter: "Paging", "page": page, "per_page": size}).get_json()
            assert (data["total"], data["pages"], data["page"]) == (total, pages, page)
            assert len(data[key]) == max(0, min(size, total - (page - 1) * size))
        empty = client.get(path, query_string={parameter: "Missing title"}).get_json()
        assert (empty["total"], empty["pages"], empty[key]) == (0, 0, [])


def test_title_keys_normalize_width_case_and_word_separators():
    from utils.catalog_search import title_key

    assert title_key("STEINS;GATE_0") == title_key("Ｓｔｅｉｎｓ：Ｇａｔｅ ０") == "steinsgate0"
    assert title_key("Straße・時光_代理人!") == "strasse時光代理人"
    assert title_key("Cafe\u0301") == title_key("CAFÉ") == "café"
    assert title_key(None) == title_key("---") == ""
