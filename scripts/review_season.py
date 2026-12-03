"""Reconcile complete season rosters and published episode listings before an attended write.

Reads public metadata only. Produces a candidate manifest, an exception list and
a per-title coverage ledger. Review these against the broadcaster or distributor.
"""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
import re


def read(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf8") as f:
        return json.load(f)


def utc(value):
    return (
        datetime.fromisoformat(value)
        .astimezone(timezone.utc)
        .strftime("%Y-%m-%dT%H:%M:%SZ")
    )


def provider_id(url):
    match = re.search(r"/anime/(\d+)", url or "")
    return int(match[1]) if match else None


def reconcile(rosters, timetable, catalog, official, decisions=None, facts=None):
    decisions, facts = decisions or {}, facts or {}
    revised = {f["local"]: f for f in facts.get("facts", [])}
    anime = {r[0]: r for r in catalog["anime"]}
    by_al = {r[1]: r for r in anime.values() if r[1]}
    by_mal = {r[2]: r for r in anime.values() if r[2]}
    stored = {(r[0], r[1]): r for r in catalog["episodes"]}
    merged, listings, ledger, issues = {}, defaultdict(list), {}, []

    def identify(aid, mid):
        a, m = by_al.get(aid), by_mal.get(mid)
        if a and aid in decisions.get("prefer_anilist", []):
            return a
        if a and m and a[0] != m[0]:
            return None
        if m and aid and m[1] not in (None, aid):
            return None
        return a or m

    def include(i, title, source):
        item = ledger.setdefault(i, {"title": title, "sources": set(), "timed": set()})
        item["sources"].add(source)

    def candidate(r, ep, kind, at, source, url):
        if type(ep) != int or ep < 1 or not at:
            return
        count = revised[r[0]]["count"] if r[0] in revised else r[7]
        if count and ep > count:
            issues.append([r[3], ep, kind, "Number exceeds catalog episode total", url])
            return
        key = (r[0], ep, kind)
        merged[key] = {
            "anime_id": r[0],
            "anilist_id": r[1],
            "mal_id": r[2],
            "episode": ep,
            "track": kind,
            "at": utc(at),
            "source": source,
            "url": url,
        }

    for season in rosters:
        for m in season["mal"]:
            alias = decisions.get("grouped_mal", {}).get(str(m["id"])) or decisions.get(
                "link_mal", {}
            ).get(str(m["id"]))
            r = anime.get(alias) or identify(None, m["id"])
            include(r[0] if r else f"MAL-{m['id']}", m["title"], "MyAnimeList")
        for a in season["anilist"]:
            if a["id"] in decisions.get("restricted_anilist", []):
                continue
            r = identify(a["id"], a["idMal"])
            include(
                r[0] if r else f"AL-{a['id']}",
                a["title"]["english"] or a["title"]["romaji"],
                "AniList",
            )
        for listing in season["episodes"]:
            m = listing["media"]
            r = identify(m["id"], m["idMal"])
            if r:
                include(r[0], r[4] or r[3], "AniList timetable")
                if (
                    m.get("format") == "MOVIE"
                    and datetime.fromtimestamp(
                        listing["airingAt"], timezone.utc
                    ).strftime("%H:%M")
                    == "15:00"
                ):
                    continue  # Japanese theatrical release date, no supported public showtime.
                candidate(
                    r,
                    listing["episode"],
                    "sub",
                    datetime.fromtimestamp(
                        listing["airingAt"], timezone.utc
                    ).isoformat(),
                    "anilist",
                    "https://anilist.co/anime/" + str(m["id"]),
                )
    for line in timetable["rows"]:
        detail = timetable["titles"].get(line["route"]) or {}
        urls = detail.get("websites") or {}
        r = identify(provider_id(urls.get("aniList")), provider_id(urls.get("mal")))
        if not r:
            issues.append(
                [
                    line["title"],
                    line.get("episodeNumber"),
                    line["track"],
                    "Unmatched provider IDs",
                    "https://animeschedule.net/anime/" + line["route"],
                ]
            )
            continue
        include(r[0], r[4] or r[3], "AnimeSchedule")
        if line["route"] in decisions.get("skip_provider_numbers", []):
            continue
        if not line.get("episodeNumber"):
            continue
        listings[(r[0], line["episodeNumber"], line["track"])].append(line)
    # Broadcast and English releases are different. Where both are known the
    # viewer gets the English sub time. Broadcast-only timestamps stay labeled.
    for track, source in [
        ("raw", "broadcast_timetable"),
        ("sub", "english_sub"),
        ("dub", "animeschedule"),
    ]:
        for (i, ep, t), observations in listings.items():
            if t != track:
                continue
            kind = "dub" if track == "dub" else "sub"
            url = "https://animeschedule.net/anime/" + observations[0]["route"]
            eligible = {
                utc(r["episodeDate"])
                for r in observations
                if r.get("airingStatus") not in ("delayed-air", "on-hiatus")
                and not (
                    r.get("delayedFrom")
                    and r.get("delayedUntil")
                    and utc(r["delayedFrom"])
                    <= utc(r["episodeDate"])
                    < utc(r["delayedUntil"])
                )
            }
            if len(eligible) != 1:
                issues.append(
                    [
                        anime[i][3],
                        ep,
                        track,
                        "Conflicting times"
                        if eligible
                        else "Delay without a confirmed replacement",
                        url,
                    ]
                )
                if kind == "sub" and not eligible:
                    merged.pop((i, ep, kind), None)
                continue
            at = eligible.pop()
            old = merged.get((i, ep, kind))
            if track == "raw" and old and old["at"] != at:
                old["source"] = "broadcast_disputed"
                # Preserve the listed time and disclose the disagreement.
                issues.append(
                    [anime[i][3], ep, track, "Broadcast providers disagree", url]
                )
                continue
            candidate(anime[i], ep, kind, at, source, url)
    holds = []
    for rule in decisions.get("unconfirmed_runs", []):
        local = by_al[rule["anilist_id"]]
        for key, v in list(merged.items()):
            if (
                key[0] == local[0]
                and key[1] >= rule["first_episode"]
                and key[2] == rule["track"]
                and v["source"] == "anilist"
            ):
                holds.append(merged.pop(key) | {"url": rule["url"]})
    for claim in official:
        r = identify(claim.get("anilist_id"), claim.get("mal_id"))
        if not r:
            raise ValueError(f"Official claim needs a known edition: {claim}")
        include(r[0], r[4] or r[3], "Official schedule")
        old = merged.get((r[0], claim["episode"], claim["track"]))
        if (
            claim["source"] == "official_broadcast"
            and old
            and old["source"] == "english_sub"
        ):
            continue
        candidate(
            r,
            claim["episode"],
            claim["track"],
            claim["at"],
            claim["source"],
            claim["url"],
        )
    for (i, e, k), v in merged.items():
        old = stored.get((i, e))
        n = 2 if k == "sub" else 3
        v["previous"] = old[n] if old else None
        v["previous_source"] = old[n + 2] if old else None
        ledger[i]["timed"].add(k)
    return {
        "events": list(merged.values()),
        "holds": holds,
        "issues": issues,
        "roster": [
            {
                "id": i,
                "title": v["title"],
                "sources": sorted(v["sources"]),
                "timed": sorted(v["timed"]),
            }
            for i, v in ledger.items()
        ],
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--catalog", type=Path, required=True)
    p.add_argument("--timetables", type=Path, required=True)
    p.add_argument("--decisions", type=Path)
    p.add_argument("--facts", type=Path)
    p.add_argument("--official", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("rosters", nargs="+", type=Path)
    a = p.parse_args()
    result = reconcile(
        [read(r) for r in a.rosters],
        read(a.timetables),
        read(a.catalog),
        read(a.official),
        read(a.decisions) if a.decisions else None,
        read(a.facts) if a.facts else None,
    )
    a.out.write_text(json.dumps(result, ensure_ascii=False), encoding="utf8")
    print(
        len(result["roster"]), "roster entries;", len(result["events"]), "dated tracks"
    )
    print(Counter(i[3] for i in result["issues"]))
