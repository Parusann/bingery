"""Tests for the schedule-window anti-drift refresh (sync_anilist.window_refresh
and POST /api/anilist/sync mode="window")."""

from datetime import datetime, timedelta, timezone

import sync_anilist
from models import db, Anime, Episode

NOW = datetime.now(timezone.utc).replace(tzinfo=None)


def test_calendar_discovers_missing_titles_and_replays_reschedules(client, monkeypatch):
    from utils.anilist import AniListClient, CALENDAR_QUERY

    now = datetime(2026, 11, 29, 13, tzinfo=timezone.utc)
    first = {"id": 501, "title": {"romaji": "Returning show"}, "status": "RELEASING"}
    other = {"id": 502, "title": {"romaji": "Season premiere"}, "status": "NOT_YET_RELEASED"}
    start = datetime(2026, 11, 21, tzinfo=timezone.utc)
    end = datetime(2026, 12, 14, tzinfo=timezone.utc)
    new_time = int(now.timestamp())
    pages_seen = []

    def upstream(self, query, params):
        assert query == CALENDAR_QUERY
        assert params["start"] == int(start.timestamp()) - 1
        assert params["end"] == int(end.timestamp())
        page = params["page"]
        pages_seen.append(page)
        if page == 1:
            episodes = [
                {"media": first, "episode": 100, "airingAt": new_time},
                {"media": first, "episode": 101, "airingAt": new_time + 604800},
            ]
        else:
            assert page == 2
            episodes = [{"media": other, "episode": 1, "airingAt": new_time + 7200}]
        return {"Page": {"airingSchedules": episodes, "pageInfo": {"hasNextPage": page == 1}}}

    monkeypatch.setattr(sync_anilist, "_utcnow", lambda: now)
    monkeypatch.setattr(AniListClient, "_request", upstream)
    monkeypatch.setenv("ADMIN_SYNC_SECRET", "calendar-secret")
    body = {"mode": "calendar"}
    headers = {"X-Admin-Secret": "calendar-secret"}
    assert client.post("/api/anilist/sync", json=body).status_code == 401
    first_sync = client.post("/api/anilist/sync", json=body, headers=headers)
    assert first_sync.status_code == 200
    assert first_sync.json["titles"] == 2 and first_sync.json["releases"] == 3

    episode = Episode.query.filter_by(episode_number=100).one()
    dub = now.replace(tzinfo=None) + timedelta(days=10)
    episode.air_date_dub = dub
    episode.dub_source = "animeschedule"
    db.session.commit()
    new_time += 900
    assert client.post("/api/anilist/sync", json=body, headers=headers).status_code == 200
    db.session.expire_all()
    assert pages_seen == [1, 2, 1, 2]
    assert Anime.query.count() == 2 and Episode.query.count() == 3
    assert episode.air_date_sub == now.replace(tzinfo=None) + timedelta(minutes=15)
    assert episode.air_date_dub == dub and episode.dub_source == "animeschedule"


def test_seasonal_ingest_and_window_refresh_keep_next_episode(client, app, monkeypatch):
    from utils.anilist import AniListClient

    premiere = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=1)
    media = {
        "id": 701, "title": {"romaji": "Season premiere"}, "status": "RELEASING",
        "nextAiringEpisode": {"episode": 1, "airingAt": int(premiere.timestamp())},
    }

    def upstream(self, query, variables):
        if "page" in variables:
            return {"Page": {
                "media": [media],
                "pageInfo": {"currentPage": 1, "lastPage": 1, "hasNextPage": False},
            }}
        assert variables["id"] == media["id"]
        return {"Media": media}

    monkeypatch.setattr(AniListClient, "_request", upstream)
    monkeypatch.setenv("ADMIN_SYNC_SECRET", "test-secret")

    def sync(body):
        response = client.post(
            "/api/anilist/sync", headers={"X-Admin-Secret": "test-secret"}, json=body,
        )
        assert response.status_code == 200 and response.get_json()["synced"] == 1

    sync({"mode": "seasonal", "season": "FALL", "year": 2026})
    assert Episode.query.one().air_date_sub == premiere.replace(tzinfo=None)

    next_week = premiere + timedelta(days=7)
    media["nextAiringEpisode"] = {"episode": 2, "airingAt": int(next_week.timestamp())}
    sync({"mode": "window"})
    ep = Episode.query.filter_by(episode_number=2).one()
    old_write = premiere.replace(tzinfo=None) - timedelta(days=30)
    ep.air_date_dub = next_week.replace(tzinfo=None)
    ep.dub_source = "animeschedule"
    ep.updated_at = old_write
    db.session.commit()
    sync({"mode": "window"})
    db.session.expire_all()
    assert ep.updated_at == old_write
    episodes = Episode.query.order_by(Episode.episode_number).all()
    assert [(ep.episode_number, ep.air_date_sub, ep.sub_source) for ep in episodes] == [
        (1, premiere.replace(tzinfo=None), "anilist"),
        (2, next_week.replace(tzinfo=None), "anilist"),
    ]
    rescheduled = next_week + timedelta(hours=2)
    media["nextAiringEpisode"]["airingAt"] = int(rescheduled.timestamp())
    sync({"mode": "window"})
    db.session.expire_all()
    assert ep.air_date_sub == rescheduled.replace(tzinfo=None)
    assert ep.air_date_dub == next_week.replace(tzinfo=None)


def _mk(title, status, anilist_id, last_sub_delta_days):
    anime = Anime(title=title, status=status, anilist_id=anilist_id)
    db.session.add(anime)
    db.session.flush()
    db.session.add(Episode(
        anime_id=anime.id, episode_number=1,
        air_date_sub=NOW + timedelta(days=last_sub_delta_days),
    ))
    return anime


def test_window_cohort_selects_drift_candidates_longest_quiet_first(
    app, monkeypatch
):
    with app.app_context():
        _mk("Quiet Two Weeks", "Currently Airing", 101, -14)
        _mk("Aired Yesterday", "Currently Airing", 102, -1)
        _mk("Premieres Soon", "Upcoming", 103, +5)
        # A finished-marked show with window episodes is INCLUDED: if that
        # status is wrong, the serving guards are silently hiding real
        # episodes and only a refresh can heal it.
        _mk("Marked Finished", "Finished Airing", 104, -3)
        _mk("Long Gone", "Currently Airing", 105, -90)        # excluded: window
        _mk("Far Future", "Upcoming", 106, +90)               # excluded: window
        no_id = Anime(title="No AniList Id", status="Currently Airing")
        db.session.add(no_id)
        db.session.flush()
        db.session.add(Episode(anime_id=no_id.id, episode_number=1,
                               air_date_sub=NOW))               # excluded: null id
        db.session.commit()

        captured = {}

        def fake_sync_ids(client, ids, dry_run=False):
            captured["ids"] = list(ids)
            return {"requested": len(ids), "synced": len(ids), "failed": 0}

        monkeypatch.setattr(sync_anilist, "sync_ids", fake_sync_ids)
        summary = sync_anilist.window_refresh(object())

    # Window cohort ordered by how long each show has been quiet.
    assert captured["ids"] == [101, 104, 102, 103]
    assert summary["cohort"] == 4
    assert summary["refreshed"] == 4
    assert summary["capped"] is False


def test_window_cap_is_loud_and_keeps_longest_quiet(app, monkeypatch, capsys):
    with app.app_context():
        _mk("Quietest", "Currently Airing", 201, -20)
        _mk("Quieter", "Currently Airing", 202, -10)
        _mk("Recent", "Currently Airing", 203, -1)
        db.session.commit()

        monkeypatch.setattr(
            sync_anilist, "sync_ids",
            lambda client, ids, dry_run=False: {
                "requested": len(ids), "synced": len(ids), "failed": 0,
            },
        )
        summary = sync_anilist.window_refresh(object(), max_ids=2)

    out = capsys.readouterr().out
    assert summary["capped"] is True
    assert summary["refreshed"] == 2
    assert summary["cohort"] == 3
    assert "COVERAGE CAP" in out


def _capture_sync(monkeypatch):
    captured = []

    def fake_sync_ids(client, ids, dry_run=False):
        captured.append(list(ids))
        return {"requested": len(ids), "synced": len(ids), "failed": 0}

    monkeypatch.setattr(sync_anilist, "sync_ids", fake_sync_ids)
    return captured


def test_window_cap_rotates_so_every_cohort_show_is_covered(app, monkeypatch):
    # 10 shows, budget 4: 2 longest-quiet head slots + 2 rotating slots over
    # an 8-show tail, so 4 consecutive days must cover the whole cohort.
    with app.app_context():
        for i in range(10):
            _mk(f"Show {i}", "Currently Airing", 300 + i, -20 + i)
        db.session.commit()
        captured = _capture_sync(monkeypatch)
        for day in range(1000, 1004):
            summary = sync_anilist.window_refresh(
                object(), max_ids=4, rotation_day=day
            )
            assert summary["refreshed"] == 4
            assert summary["capped"] is True

    for run in captured:
        assert run[:2] == [300, 301]          # head is always refreshed
        assert len(set(run)) == 4             # no duplicates within a run
    covered = set().union(*captured)
    assert covered == {300 + i for i in range(10)}


def test_window_cap_reaches_stale_show_with_future_ghost_row(app, monkeypatch):
    # Regression: a show AniList reports finished but we still mark airing
    # has a future-dated ghost episode, so it sorts LAST (freshest). A plain
    # head slice never refreshed it and the leak alarm fired every day.
    with app.app_context():
        for i in range(8):
            _mk(f"Quiet {i}", "Currently Airing", 400 + i, -20 + i)
        _mk("Stale Airing With Ghost", "Currently Airing", 499, +3)
        db.session.commit()
        captured = _capture_sync(monkeypatch)
        # budget 4 -> 2 rotating slots over a 7-show tail: 4 days suffice.
        for day in range(2000, 2004):
            sync_anilist.window_refresh(object(), max_ids=4, rotation_day=day)

    assert any(499 in run for run in captured)


def test_sync_endpoint_window_mode(client, monkeypatch):
    monkeypatch.setenv("ADMIN_SYNC_SECRET", "s3cret")
    monkeypatch.setattr("utils.anilist.AniListClient", lambda: object())

    seen = {}

    def fake_window_refresh(client_obj, **kwargs):
        seen.update(kwargs)
        return {"requested": 3, "synced": 3, "failed": 0,
                "cohort": 3, "refreshed": 3, "capped": False,
                "days_back": kwargs["days_back"],
                "days_forward": kwargs["days_forward"]}

    monkeypatch.setattr("sync_anilist.window_refresh", fake_window_refresh)
    r = client.post(
        "/api/anilist/sync",
        json={"mode": "window", "days_back": 30, "max_ids": 999},
        headers={"X-Admin-Secret": "s3cret"},
    )
    assert r.status_code == 200
    body = r.get_json()
    assert body["mode"] == "window"
    assert body["synced"] == 3
    assert seen["days_back"] == 30
    assert seen["max_ids"] == 120      # clamped from 999 (gunicorn budget)
    assert seen["days_forward"] == 28  # default


def test_sync_endpoint_window_mode_rejects_bad_ints(client, monkeypatch):
    monkeypatch.setenv("ADMIN_SYNC_SECRET", "s3cret")
    r = client.post(
        "/api/anilist/sync",
        json={"mode": "window", "days_back": "soon"},
        headers={"X-Admin-Secret": "s3cret"},
    )
    assert r.status_code == 400


def test_sync_endpoint_window_mode_requires_secret(client, monkeypatch):
    monkeypatch.setenv("ADMIN_SYNC_SECRET", "s3cret")
    r = client.post("/api/anilist/sync", json={"mode": "window"})
    assert r.status_code == 401


def test_sync_endpoint_window_errors_do_not_leak_exception_text(
    client, monkeypatch
):
    monkeypatch.setenv("ADMIN_SYNC_SECRET", "s3cret")
    monkeypatch.setattr("utils.anilist.AniListClient", lambda: object())

    def boom(*a, **k):
        raise RuntimeError("secret internals: /data/bingery.db")

    monkeypatch.setattr("sync_anilist.window_refresh", boom)
    r = client.post(
        "/api/anilist/sync",
        json={"mode": "window"},
        headers={"X-Admin-Secret": "s3cret"},
    )
    assert r.status_code == 502
    body = r.get_json()
    assert body == {"error": "Window refresh failed."}
    assert "secret internals" not in r.get_data(as_text=True)


def test_sync_endpoint_window_clamps_lower_bounds(client, monkeypatch):
    monkeypatch.setenv("ADMIN_SYNC_SECRET", "s3cret")
    monkeypatch.setattr("utils.anilist.AniListClient", lambda: object())
    seen = {}

    def fake(client_obj, **kwargs):
        seen.update(kwargs)
        return {"requested": 0, "synced": 0, "failed": 0,
                "cohort": 0, "refreshed": 0, "capped": False}

    monkeypatch.setattr("sync_anilist.window_refresh", fake)
    r = client.post(
        "/api/anilist/sync",
        json={"mode": "window", "days_back": 0, "days_forward": -5,
              "max_ids": 1},
        headers={"X-Admin-Secret": "s3cret"},
    )
    assert r.status_code == 200
    assert seen == {"days_back": 1, "days_forward": 1, "max_ids": 10}


def test_window_refresh_forwards_dry_run(app, monkeypatch):
    with app.app_context():
        _mk("Dry Run Show", "Currently Airing", 301, -2)
        db.session.commit()
        captured = {}

        def fake_sync_ids(client, ids, dry_run=False):
            captured["dry_run"] = dry_run
            captured["ids"] = list(ids)
            return {"requested": len(ids), "synced": 0, "failed": 0}

        monkeypatch.setattr(sync_anilist, "sync_ids", fake_sync_ids)
        sync_anilist.window_refresh(object(), dry_run=True)

    assert captured["dry_run"] is True
    assert captured["ids"] == [301]


def test_cli_window_branch_exit_codes(app, monkeypatch):
    calls = {}

    def fake_window_refresh(client, dry_run=False):
        calls["dry_run"] = dry_run
        return calls["summary"]

    monkeypatch.setattr(sync_anilist, "window_refresh", fake_window_refresh)

    calls["summary"] = {"requested": 3, "synced": 3, "failed": 0}
    assert sync_anilist.main(["--window", "--dry-run"]) == 0
    assert calls["dry_run"] is True

    # Empty cohort is success, not failure.
    calls["summary"] = {"requested": 0, "synced": 0, "failed": 0}
    assert sync_anilist.main(["--window"]) == 0

    # Every requested id failing is a failure exit.
    calls["summary"] = {"requested": 3, "synced": 0, "failed": 3}
    assert sync_anilist.main(["--window"]) == 1
