import gzip
import json
import sqlite3

from models import Anime, Genre, Tag, db
from scripts.backfill_catalog import export_changes, prepare, run_import
from utils import similarity


def test_missing_editions_follow_reviewed_parents_and_skip_conflicts(tmp_path):
    from scripts.apply_catalog_details import fill_missing_editions

    database = tmp_path / "catalog.sqlite"
    with sqlite3.connect(database) as conn:
        conn.executescript("""
            create table anime(id integer primary key, anilist_id integer, mal_id integer);
            create table anime_edition(anime_id integer primary key, format text, start_here integer, franchise integer);
            insert into anime values (1,101,201),(2,102,202),(3,103,203),(4,104,204);
            insert into anime_edition values(1,'TV',0,99);
        """)
    source = tmp_path / "editions.jsonl"
    title = {"english": None, "romaji": "An installment"}
    records = [{"id": aid, "idMal": mal, "parents": parent, "format": "TV", "title": title}
               for aid, mal, parent in ((103, 203, [102]), (102, 202, [101]), (104, 700, []))]
    source.write_text("\n".join(map(json.dumps, records)), encoding="utf8")
    expected = {"added": 2, "already_present": 0, "unresolved": 1, "unknown_format": 0}
    assert fill_missing_editions(database, source, preview=True) == expected
    assert fill_missing_editions(database, source, preview=False) == expected
    assert fill_missing_editions(database, source, preview=True)["added"] == 0
    with sqlite3.connect(database) as conn:
        assert conn.execute("select anime_id,start_here,franchise from anime_edition order by anime_id").fetchall() == [
            (1, 0, 99), (2, 0, 99), (3, 0, 99),
        ]


def test_imported_show_can_be_found_and_recommended(client, app, tmp_path, monkeypatch):
    seed = Anime(title="Time Detective", year=2021, episodes=11, api_score=8)
    seed.official_genres = [Genre(name="Mystery")]
    db.session.add_all([seed, Tag(name="Time Travel"), Genre(name="Ecchi")])
    db.session.commit()
    seed_id = seed.id
    db.session.remove()

    metadata = {"repository": "example", "lastUpdate": "2026-11-22", "license": "ODbL-1.0"}
    title = {"title": "Shiguang Dailiren", "synonyms": ["Link Click", "時光代理人", "LINK CLICK"],
             "sources": ["https://anilist.co/anime/126403", "https://anime-planet.com/anime/link-click"],
             "tags": ["mystery", "time travel"], "episodes": 11, "status": "FINISHED",
             "score": {"arithmeticMean": 8.5, "median": 8.4}, "animeSeason": {"year": 2021, "season": "SPRING"}}
    restricted = {**title, "title": "Restricted", "synonyms": [], "tags": ["ecchi"],
                  "sources": ["https://kitsu.app/anime/777"]}
    explicit = {**title, "title": "Explicit", "sources": ["https://anilist.co/anime/777"]}
    other_edition = {**explicit, "tags": ["hentai"]}
    source = tmp_path / "source.jsonl"
    source.write_text("\n".join(map(json.dumps, (metadata, title, restricted, explicit, other_edition))), encoding="utf-8")
    bundle = tmp_path / "bundle.gz"
    prepare([source], bundle)
    raw = db.engine.raw_connection()
    try:
        conn = raw.driver_connection
        assert run_import(conn, bundle) == {"created": 2, "explicit": 2}
        assert run_import(conn, bundle) == {"matched": 2, "explicit": 2}
        export = tmp_path / "changes.gz"
        export_changes(conn, export)
        with gzip.open(export, "rt", encoding="utf-8") as src:
            header, *changes = map(json.loads, src)
        assert header["sources"][0]["repository"] == "example"
        assert len(changes) == 2
    finally:
        raw.close()

    matched = Anime.query.filter_by(anilist_id=126403).one()
    assert matched.title_english == "Link Click"
    assert matched.api_score == 8.5
    assert [(t.tag.name, t.rank) for t in matched.tag_links] == [("Time Travel", 50)]
    for path, field, key in [("/api/anime", "search", "anime"), ("/api/search/full", "q", "results"),
                             ("/api/search/autocomplete", "q", "results")]:
        response = client.get(path, query_string={field: "時光代理人"})
        assert [r["id"] for r in response.get_json()[key]] == [matched.id]

    monkeypatch.setattr(similarity, "_TAG_INDEX", None)
    monkeypatch.setattr(similarity, "_TAG_IDF", None)
    recs = similarity.similar_to(db.session.get(Anime, seed_id))["similar"]
    assert [r["id"] for r in recs] == [matched.id]
    assert [r["id"] for r in similarity.similar_to(matched)["similar"]] == [seed_id]


def test_conflicting_ids_preserve_existing_records(app, tmp_path):
    db.session.add_all([Anime(title="First", anilist_id=1), Anime(title="Second", mal_id=2)])
    db.session.commit()
    db.session.remove()
    row = {"title": "Could be either", "tags": ["action"],
           "sources": ["https://anilist.co/anime/1", "https://myanimelist.net/anime/2"]}
    bundle = tmp_path / "bundle.gz"
    with gzip.open(bundle, "wt", encoding="utf-8") as dest:
        dest.write(json.dumps({"snapshot": {"sha256": "example"}}) + "\n" + json.dumps(row))
    raw = db.engine.raw_connection()
    try:
        assert run_import(raw.driver_connection, bundle) == {"conflicting_records": 1}
    finally:
        raw.close()
    assert {a.title for a in Anime.query.all()} == {"First", "Second"}


def test_unrated_catalog_title_is_searchable_without_inventing_genres_or_score(client, app, tmp_path):
    row = {"title": "New Original", "status": "UPCOMING", "tags": [], "score": {"arithmeticMean": 10},
           "sources": ["https://anisearch.com/anime/999"]}
    bundle = tmp_path / "new.gz"
    with gzip.open(bundle, "wt", encoding="utf-8") as dest:
        dest.write(json.dumps({"snapshot": {"sha256": "example"}}) + "\n" + json.dumps(row))
    raw = db.engine.raw_connection()
    try:
        assert run_import(raw.driver_connection, bundle) == {"created": 1}
    finally:
        raw.close()
    hit, = client.get("/api/anime", query_string={"search": "New Original"}).get_json()["anime"]
    assert hit["api_score"] is None
    assert hit["status"] == "Upcoming"
    assert hit["official_genres"] == []
