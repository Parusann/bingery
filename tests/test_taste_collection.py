from datetime import datetime, timedelta, timezone
from models import (
    Anime,
    AnimeEdition,
    GuideExample,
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
    client.delete("/api/schedule/subscription", headers=headers)
    assert client.get(path).status_code == 404
