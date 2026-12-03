"""Prepare exact-ID metadata, episode caps and announced dates before a season review."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import json
import os
from dotenv import load_dotenv

from review_season import read
from season_roster import fetch

QUERY = """query($ids:[Int]){Page(perPage:50){media(type:ANIME,id_in:$ids){
id idMal title{romaji english native} episodes status startDate{year month day} genres isAdult format}}}"""
STATUS = {
    "NOT_YET_RELEASED": "Upcoming",
    "RELEASING": "Currently Airing",
    "FINISHED": "Finished Airing",
    "CANCELLED": "Cancelled",
    "HIATUS": "On Hiatus",
}


def prepare(rosters, check, catalog, decisions):
    ids = {r["id"] for s in rosters for r in s["anilist"]}
    ids.update(r["media"]["id"] for s in rosters for r in s["episodes"])
    by_al = {r[1]: r for r in catalog["anime"] if r[1]}
    by_mal = {r[2]: r for r in catalog["anime"] if r[2]}
    for entry in catalog["anime"]:
        if entry[1] and any(
            issue[0] == entry[3]
            for issue in check["issues"]
            if issue[3] == "Number exceeds catalog episode total"
        ):
            ids.add(entry[1])
    facts = []
    ids = sorted(ids)
    for i in range(0, len(ids), 50):
        rows = fetch(
            "POST",
            "https://graphql.anilist.co",
            json={"query": QUERY, "variables": {"ids": ids[i : i + 50]}},
        )["data"]["Page"]["media"]
        for a in rows:
            old = by_al.get(a["id"])
            if old and not a["isAdult"]:
                facts.append(
                    {
                        "local": old[0],
                        "al": a["id"],
                        "was_count": old[7],
                        "count": a["episodes"],
                        "was_status": old[6],
                        "status": STATUS.get(a["status"], old[6]),
                    }
                )
    missing = []
    for season in rosters:
        for m in season["mal"]:
            if m["id"] in by_mal or any(n["id"] == m["id"] for n in missing):
                continue
            if str(m["id"]) not in decisions.get("new_mal", []) and str(
                m["id"]
            ) not in decisions.get("link_mal", {}):
                continue
            node = fetch(
                "GET",
                "https://api.myanimelist.net/v2/anime/" + str(m["id"]),
                headers={"X-MAL-CLIENT-ID": os.environ["MAL_CLIENT_ID"]},
                params={
                    "fields": "alternative_titles,synopsis,nsfw,rating,genres,media_type,start_date,start_season,num_episodes,status"
                },
            )
            if node.get("nsfw") == "black" or {
                v["name"] for v in node.get("genres", [])
            } & {"Hentai", "Erotica"}:
                continue
            missing.append(node)
    announcements = {}
    for season in rosters:
        for a in season["anilist"]:
            local = by_al.get(a["id"])
            if not local:
                continue
            d = a["startDate"]
            day = None
            if all(d.get(k) for k in ["year", "month", "day"]):
                day = f"{d['year']:04}-{d['month']:02}-{d['day']:02}"
            announcements[local[0]] = dict(
                local=local[0],
                al=a["id"],
                year=season["year"],
                season=season["season"],
                date=day,
                url="https://anilist.co/anime/" + str(a["id"]),
            )
        for m in season["mal"]:
            local = by_mal.get(m["id"])
            if not local or local[0] in announcements or not m.get("start_date"):
                continue
            # MAL includes shows that began in an earlier season. Preserve their original premiere.
            start = m["start_date"]
            if (
                len(start) < 7
                or int(start[:4]) != season["year"]
                or ("winter", "spring", "summer", "fall")[(int(start[5:7]) - 1) // 3]
                != season["season"]
            ):
                continue
            announcements[local[0]] = dict(
                local=local[0],
                mal=m["id"],
                year=season["year"],
                season=season["season"],
                date=start if len(start) == 10 else None,
                url="https://myanimelist.net/anime/" + str(m["id"]),
            )
    return dict(
        facts=facts, announcements=list(announcements.values()), missing=missing
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("review", "catalog", "decisions", "out"):
        p.add_argument("--" + key, required=True, type=Path)
    p.add_argument("rosters", nargs="+", type=Path)
    a = p.parse_args()
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    data = prepare(
        [read(x) for x in a.rosters], read(a.review), read(a.catalog), read(a.decisions)
    )
    a.out.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
    print({k: len(v) for k, v in data.items()})
