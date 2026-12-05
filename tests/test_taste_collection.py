from datetime import datetime, timedelta, timezone
from models import (
    Anime,
    AnimeEdition,
    GuideExample,
    GuidePickOutcome,
    PickOutcome,
    WatchlistEntry,
    Episode,
    db,
)
from routes.contributions import collect_reply, now


def test_collection_is_prospective_optional_and_revocable(client, auth_headers):
    headers, user = auth_headers
    anime = Anime(title="My example")
    db.session.add(anime)
    db.session.commit()
    receipt = dict(
        response_id="a" * 32,
        user_id=user.id,
        prompt="email test@example.org",
        response="Try the example",
        provider="test",
        model="v1",
        response_context={"suggested_anime": [{"id": anime.id}]},
    )
    before = now() - timedelta(seconds=3)
    collect_reply(receipt, before)
    assert GuideExample.query.count() == 0
    assert (
        client.put(
            "/api/taste/contributions", json={"enabled": True}, headers=headers
        ).status_code
        == 200
    )
    collect_reply(receipt, before)
    assert GuideExample.query.count() == 0
    collect_reply(receipt, now())
    assert GuideExample.query.one().prompt == "email [email]"
    for action in ("shown", "shown", "save"):
        assert (
            client.post(
                f"/api/taste/picks/{anime.id}",
                json={"surface": "guide", "action": action},
                headers=headers,
            ).status_code
            == 200
        )
    assert PickOutcome.query.count() == 2
    assert WatchlistEntry.query.one().status == "plan_to_watch"
    client.post(
        f"/api/watchlist/anime/{anime.id}", json={"status": "watching"}, headers=headers
    )
    assert PickOutcome.query.filter_by(action="watching").count() == 1
    client.put("/api/taste/contributions", json={"enabled": False}, headers=headers)
    assert GuideExample.query.count() == PickOutcome.query.count() == 0
    assert WatchlistEntry.query.one().status == "watching"


def test_guide_outcomes_belong_to_the_consented_reply_and_visible_title(client, auth_headers):
    from flask_jwt_extended import create_access_token
    from models import User

    headers, user = auth_headers
    other = User(username="another", email="other@example.test", password_hash="unused")
    title, unrelated = Anime(title="The pick"), Anime(title="Other title")
    db.session.add_all([title, unrelated, other])
    db.session.commit()
    other_headers = {"Authorization": "Bearer " + create_access_token(identity=str(other.id))}
    for session in (headers, other_headers):
        client.put("/api/taste/contributions", headers=session, json={"enabled": True})

    first, second = "a" * 32, "b" * 32
    for response_id in (first, second):
        collect_reply(dict(response_id=response_id, user_id=user.id, prompt="Find a show",
                           response="Try the pick", provider="test", model="v1",
                           response_context={"suggested_anime": [{"id": title.id}]}), now())

    def pick(response_id, action, anime_id=None, session=None):
        response = client.post(f"/api/taste/picks/{anime_id or title.id}", headers=session or headers,
                               json={"surface": "guide", "action": action, "response_id": response_id})
        assert response.status_code == 200

    pick(first, "shown")
    pick(first, "shown")
    pick(second, "shown")
    pick(second, "seen")
    pick(first, "save", unrelated.id)
    pick(first, "save", session=other_headers)
    pick(first, "less")
    pick(first, "undo_less")
    assert {(o.response_id, o.action) for o in GuidePickOutcome.query.all()} == {
        (first, "shown"), (second, "shown"), (second, "already_seen")}
    # An edit to notes or progress cannot create a second status transition.
    path = f"/api/watchlist/anime/{title.id}"
    client.post(path, json={"notes": "Remember episode 3"}, headers=headers)
    assert WatchlistEntry.query.filter_by(user_id=user.id, anime_id=title.id).one().status == "completed"
    assert not PickOutcome.query.filter_by(user_id=user.id, action="completed").count()
    for status in ("watching", "completed"):
        client.post(path, json={"status": status}, headers=headers)
    assert PickOutcome.query.filter_by(user_id=user.id, action="completed").count() == 1
    client.put("/api/taste/contributions", headers=headers, json={"enabled": False})
    client.put("/api/taste/contributions", headers=headers, json={"enabled": True})
    pick(first, "shown")
    assert GuidePickOutcome.query.count() == 0


def test_public_filters_and_private_calendar(client, auth_headers):
    headers, user = auth_headers
    base = Anime(title="Star; Shine", episodes=10, status="Finished Airing", year=2020)
    next_season = Anime(title="Star Shine Season 2", year=2023, episodes=12)
    db.session.add_all([base, next_season])
    db.session.flush()
    for a, starter in [(base, True), (next_season, False)]:
        db.session.add(
            AnimeEdition(
                anime_id=a.id,
                format="Movie" if starter else "TV",
                franchise=42,
                start_here=starter,
            )
        )
    db.session.add(WatchlistEntry(user_id=user.id, anime_id=base.id, status="watching"))
    db.session.add(
        Episode(
            anime_id=base.id, episode_number=1, air_date_dub=datetime.now(timezone.utc)
        )
    )
    db.session.commit()
    assert client.get("/api/anime?search=starshine").json["total"] == 2
    assert client.get("/api/anime?filter=group").json["total"] == 1
    assert (
        client.get(
            "/api/anime?filter=starter&filter=movie&filter=short&filter=finished"
        ).json["anime"][0]["id"]
        == base.id
    )
    assert client.get("/api/schedule/week?week=2027-01-03").status_code == 200
    assert client.get("/api/schedule/week?week=2027-01-03&mine=1").status_code == 401
    path = client.put("/api/schedule/subscription?lang=dub", headers=headers).json[
        "path"
    ]
    assert b"BEGIN:VEVENT" in client.get(path).data
    assert b"BEGIN:VEVENT" not in client.get(path.replace("lang=dub", "lang=sub")).data
    from models import EpisodeAnnouncement

    due = (datetime.now(timezone.utc) + timedelta(days=4)).date()
    db.session.add(
        EpisodeAnnouncement(
            anime_id=base.id,
            episode_number=2,
            release_date=due.isoformat(),
            source_url="https://example.test/releases",
        )
    )
    db.session.commit()
    assert (
        f"DTSTART;VALUE=DATE:{due:%Y%m%d}".encode()
        in client.get(path.replace("lang=dub", "lang=sub")).data
    )
    client.delete("/api/schedule/subscription", headers=headers)
    assert client.get(path).status_code == 404


def test_three_favorite_preview_prefers_verified_starters_to_unlinked_recaps(client):
    from models import Genre

    genre = Genre(name="Mystery")
    titles = [
        Anime(title=n, status="Finished Airing", api_score=8)
        for n in ("Death Note", "Bebop", "Steins;Gate", "Pluto", "Monster", "Odd Taxi")
    ]
    recap = Anime(
        title="Death Note Rewrite 1: Visions of a God",
        status="Finished Airing",
        api_score=9.9,
    )
    for title in [*titles, recap]:
        title.official_genres.append(genre)
    db.session.add_all([*titles, recap])
    db.session.flush()
    for idx, title in enumerate(titles):
        db.session.add(
            AnimeEdition(
                anime_id=title.id, format="TV", start_here=True, franchise=100 + idx
            )
        )
    db.session.commit()
    response = client.get(
        "/api/taste/preview", query_string=[("seed", title.id) for title in titles[:3]]
    )
    assert response.status_code == 200
    assert {r["anime"]["id"] for r in response.json["recommendations"]} == {
        a.id for a in titles[3:]
    }


def test_similar_picks_use_entry_titles_and_keep_related_seasons_in_the_franchise(
    app, monkeypatch
):
    from utils import similarity

    monkeypatch.setattr(
        similarity, "franchise_anilist_ids", lambda *args, **kwargs: set()
    )
    with app.app_context():
        titles = [
            Anime(title=name, anilist_id=al, status="Finished Airing", api_score=9)
            for name, al in (
                ("Clockwork", 10),
                ("First journey", 20),
                ("Later journey", 21),
                ("Return of the clock", 11),
            )
        ]
        db.session.add_all(titles)
        db.session.flush()
        for anime, root in zip(titles, (10, 20, 20, 10)):
            db.session.add(
                AnimeEdition(
                    anime_id=anime.id,
                    format="TV",
                    franchise=root,
                    start_here=anime.anilist_id == root,
                )
            )
        db.session.commit()
        result = similarity.similar_to(titles[0])
        assert [a["id"] for a in result["similar"]] == [titles[1].id]
        assert [a["id"] for a in result["franchise"]] == [titles[3].id]
