"""Preview or apply an attended schedule review to an existing SQLite catalog."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from urllib.parse import urlsplit


def stamp(value):
    return datetime.fromisoformat(value).replace(tzinfo=None) if value else None


def save_evidence(db, aid, episode, track, at, source, url):
    db.execute(
        """insert into schedule_evidence(anime_id,episode_number,track,air_at,source,url)
        values(?,?,?,?,?,?) on conflict(anime_id,episode_number,track)
        do update set air_at=excluded.air_at,source=excluded.source,url=excluded.url
        where air_at!=excluded.air_at or source!=excluded.source or url!=excluded.url""",
        (aid, episode, track, at.isoformat(" ", timespec="microseconds"), source, url),
    )


def run(db, review, facts, decisions):
    counts = Counter()
    now = datetime.now(timezone.utc).replace(tzinfo=None).isoformat(" ")
    for hold in review.get("dub_projection_holds", []):
        first, last = hold["first_episode"], hold["last_episode"]
        url = hold["source_url"]
        if first < 1 or (last is not None and last < first) or urlsplit(url).scheme != "https":
            raise ValueError("Invalid dub projection hold")
        edition = db.execute(
            "select id from anime where anilist_id=? and mal_id=?",
            (hold["anilist_id"], hold["mal_id"]),
        ).fetchone()
        if not edition:
            raise ValueError("Dub projection hold edition changed")
        args = (edition[0], first, last, url)
        counts["dub_projection_holds_added"] += db.execute(
            """insert into dub_projection_hold(anime_id,first_episode,last_episode,source_url)
               values(?,?,?,?) on conflict(anime_id,first_episode) do nothing""", args,
        ).rowcount
        existing = db.execute(
            "select last_episode,source_url from dub_projection_hold where anime_id=? and first_episode=?",
            args[:2],
        ).fetchone()
        if tuple(existing) != (last, url):
            if hold.get("previous") != {"last_episode": existing[0], "source_url": existing[1]}:
                raise ValueError("Dub projection hold differs from an existing review")
            db.execute(
                "update dub_projection_hold set last_episode=?,source_url=? where anime_id=? and first_episode=?",
                (last, url, edition[0], first),
            )
            counts["dub_projection_holds_revised"] += 1
        counts["dub_projections_withheld"] += db.execute(
            """update episode set air_date_dub=null,dub_source=null,updated_at=?
               where anime_id=? and episode_number>=? and (? is null or episode_number<=?)
               and dub_source='synthetic_lag_8w'""", (now, edition[0], first, last, last),
        ).rowcount
    largest = {}
    for r in [*review["events"], *review.get("holds", [])]:
        largest[r["anime_id"]] = max(largest.get(r["anime_id"], 0), r["episode"])
    for f in facts["facts"]:
        row = db.execute(
            "select episodes,status from anime where id=? and anilist_id=?",
            (f["local"], f["al"]),
        ).fetchone()
        if not row or f["al"] in decisions.get("preserve_grouped_metadata", []):
            continue
        cap = f["count"]
        if row[0] == f["was_count"] and row[0] != cap:
            if (cap and (not row[0] or cap >= row[0])) or (
                not cap and largest.get(f["local"], 0) > (row[0] or 0)
            ):
                db.execute(
                    "update anime set episodes=?,updated_at=? where id=?",
                    (cap, now, f["local"]),
                )
                counts["episode_totals_corrected"] += 1
        if row[1] == f["was_status"] and row[1] != f["status"]:
            db.execute(
                "update anime set status=?,updated_at=? where id=?",
                (f["status"], now, f["local"]),
            )
            counts["status_corrected"] += 1
    new_announcements = []
    for m in facts["missing"]:
        mid = m["id"]
        aid = decisions.get("link_mal", {}).get(str(mid))
        existing = db.execute("select id from anime where mal_id=?", (mid,)).fetchone()
        if existing:
            aid = existing[0]
        elif aid:
            changed = db.execute(
                "update anime set mal_id=? where id=? and mal_id is null", (mid, aid)
            ).rowcount
            if not changed:
                raise ValueError("A reviewed MAL link changed")
            counts["linked_titles"] += 1
        elif str(mid) in decisions["new_mal"]:
            season = m.get("start_season") or {}
            names = m.get("alternative_titles") or {}
            aid = db.execute(
                """insert into anime(mal_id,title,title_english,title_japanese,synopsis,episodes,year,season,
                  image_url,status,created_at,updated_at) values(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    mid,
                    m["title"],
                    names.get("en"),
                    names.get("ja"),
                    (m.get("synopsis") or "").split("\n\n")[0],
                    m.get("num_episodes") or None,
                    season.get("year"),
                    season.get("season"),
                    (m.get("main_picture") or {}).get("large"),
                    {
                        "finished_airing": "Finished Airing",
                        "currently_airing": "Currently Airing",
                        "not_yet_aired": "Upcoming",
                    }.get(m.get("status"), "Unknown"),
                    now,
                    now,
                ),
            ).lastrowid
            for g in m.get("genres", []):
                name = g["name"]
                db.execute(
                    "insert or ignore into genre(name,category) values(?,'standard')",
                    (name,),
                )
                db.execute(
                    "insert or ignore into anime_genres select ?,id from genre where name=?",
                    (aid, name),
                )
            counts["new_titles"] += 1
        if (
            aid
            and m.get("media_type") in {"tv", "ona", "ova", "special", "movie"}
            and m.get("start_season")
        ):
            new_announcements.append(
                dict(
                    local=aid,
                    mal=mid,
                    date=m.get("start_date")
                    if len(m.get("start_date", "")) == 10
                    else None,
                    year=m["start_season"]["year"],
                    season=m["start_season"]["season"],
                    url="https://myanimelist.net/anime/" + str(mid),
                )
            )
    for f in [*facts["announcements"], *new_announcements]:
        if f["local"] in decisions.get("duplicate_announcements", []):
            continue
        override = decisions.get("official_dates", {}).get(str(f.get("al")))
        if override:
            f = {**f, **override}
        row = db.execute(
            "select anilist_id,mal_id from anime where id=?", (f["local"],)
        ).fetchone()
        if (
            not row
            or (f.get("al") and f["al"] != row[0])
            or (f.get("mal") and f["mal"] != row[1])
        ):
            raise ValueError("Announcement edition changed")
        db.execute(
            """insert into season_announcement(anime_id,year,season,release_date,source_url)
            values(?,?,?,?,?) on conflict(anime_id) do update set year=excluded.year,season=excluded.season,
            release_date=excluded.release_date,source_url=excluded.source_url""",
            (f["local"], f["year"], f["season"], f["date"], f["url"]),
        )
    for item in decisions.get("date_only_episodes", []):
        edition = db.execute(
            "select id from anime where anilist_id=?", (item["anilist_id"],)
        ).fetchone()
        if edition is None:
            raise ValueError("Missing edition for date-only release")
        db.execute(
            """insert into episode_announcement(anime_id,episode_number,release_date,source_url)
            values(?,?,?,?) on conflict(anime_id,episode_number) do update set
            release_date=excluded.release_date,source_url=excluded.source_url""",
            (edition[0], item["episode"], item["date"], item["url"]),
        )
    for held in review.get("holds", []):
        track = held["track"]
        if track not in ("sub", "dub") or urlsplit(held["url"]).scheme != "https":
            raise ValueError("Unsupported held track")
        date_col, src_col = "air_date_" + track, track + "_source"
        feed = "anilist" if track == "sub" else "animeschedule"
        aid, n = held["anime_id"], held["episode"]
        ident = db.execute("select anilist_id from anime where id=?", (aid,)).fetchone()
        if not ident or ident[0] != held["anilist_id"]:
            raise ValueError("Hold edition changed")
        at = (
            datetime.fromisoformat(held["at"])
            .astimezone(timezone.utc)
            .replace(tzinfo=None)
        )
        row = db.execute(
            f"select {date_col},{src_col} from episode where anime_id=? and episode_number=?",
            (aid, n),
        ).fetchone()
        if not row:
            db.execute(
                f"insert into episode(anime_id,episode_number,{src_col},created_at,updated_at) values(?,?,'research_hold',?,?)",
                (aid, n, now, now),
            )
        elif row[1] in (feed, None) and (not row[0] or stamp(row[0]) == at):
            db.execute(
                f"update episode set {date_col}=NULL,{src_col}='research_hold',updated_at=? where anime_id=? and episode_number=?",
                (now, aid, n),
            )
        elif row[1] != "research_hold":
            continue
        save_evidence(db, aid, n, track, at, "research_hold", held["url"])
        counts["placeholders_withheld"] += 1
    for fact in review["events"]:
        k = fact["track"]
        source = fact["source"]
        sources = {
            "dub": {"animeschedule", "research"},
            "sub": {
                "anilist",
                "english_sub",
                "broadcast_timetable",
                "broadcast_disputed",
                "official_broadcast",
                "official_sub",
            },
        }
        if (
            source not in sources.get(k, set())
            or urlsplit(fact["url"]).scheme != "https"
            or fact["episode"] < 1
        ):
            raise ValueError("Invalid evidence record")
        aid, n = fact["anime_id"], fact["episode"]
        ids = db.execute(
            "select anilist_id,mal_id,episodes from anime where id=?", (aid,)
        ).fetchone()
        if (
            not ids
            or ids[0] != fact["anilist_id"]
            or (
                ids[1] != fact["mal_id"]
                and decisions.get("link_mal", {}).get(str(ids[1])) != aid
            )
            or (ids[2] and n > ids[2])
        ):
            counts["edition_or_cap_review"] += 1
            continue
        date_col, src_col = "air_date_" + k, k + "_source"
        old = db.execute(
            f"select {date_col},{src_col} from episode where anime_id=? and episode_number=?",
            (aid, n),
        ).fetchone()
        at = (
            datetime.fromisoformat(fact["at"])
            .astimezone(timezone.utc)
            .replace(tzinfo=None)
        )
        if old and stamp(old[0]) == at and old[1] == source:
            save_evidence(db, aid, n, k, at, source, fact["url"])
            counts["already_current"] += 1
            continue
        if old and (
            stamp(old[0]) != stamp(fact["previous"])
            or (old[0] and old[1] != fact["previous_source"])
        ):
            counts["changed_since_review"] += 1
            continue
        if (
            old
            and old[1] == "research_hold"
            and source not in ("official_sub", "official_broadcast", "english_sub", "research")
        ):
            counts["protected_source"] += 1
            continue
        if (
            old
            and old[0]
            and (
                str(old[1]).startswith("user:")
                or old[1]
                in ("research", "crunchyroll_rss", "official_sub", "official_broadcast")
            )
            and source not in ("official_sub", "official_broadcast", "research")
        ):
            counts["protected_source"] += 1
            continue
        if (
            old
            and old[0]
            and old[1] == "english_sub"
            and source in ("anilist", "broadcast_timetable", "broadcast_disputed")
        ):
            counts["protected_source"] += 1
            continue
        when = at.isoformat(" ", timespec="microseconds")
        if not old:
            db.execute(
                f"""insert into episode(anime_id,episode_number,{date_col},{src_col},created_at,updated_at)
                values(?,?,?,?,?,?)""",
                (aid, n, when, source, now, now),
            )
        else:
            db.execute(
                f"update episode set {date_col}=?,{src_col}=?,updated_at=? where anime_id=? and episode_number=?",
                (when, source, now, aid, n),
            )
        save_evidence(db, aid, n, k, at, source, fact["url"])
        counts[
            k
            + (
                "_added"
                if not old or not old[0]
                else "_corrected"
                if stamp(old[0]) != at
                else "_source_verified"
            )
        ] += 1
    return counts


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("database", type=Path)
    p.add_argument("review", type=Path)
    p.add_argument("facts", type=Path, nargs="?")
    p.add_argument("decisions", type=Path, nargs="?")
    p.add_argument("--apply", action="store_true")
    args = p.parse_args()
    if not args.database.is_file():
        p.error("Existing database required")
    if bool(args.facts) != bool(args.decisions):
        p.error("Supply both facts and decisions for a full season review.")
    review = json.loads(args.review.read_text(encoding="utf8"))
    facts = (json.loads(args.facts.read_text(encoding="utf8")) if args.facts
             else {"facts": [], "missing": [], "announcements": []})
    decisions = (json.loads(args.decisions.read_text(encoding="utf8")) if args.decisions
                 else review.get("decisions", {}))
    db = sqlite3.connect(args.database, timeout=50)
    db.execute("pragma foreign_keys=on")
    try:
        db.execute("begin immediate")
        result = run(db, review, facts, decisions)
        if args.apply:
            db.commit()
        else:
            db.rollback()
        print(
            json.dumps({"applied": args.apply, "counts": dict(result)}, sort_keys=True)
        )
    finally:
        db.close()
