"""Collect two independent season rosters and AniList's episode-level timetable.

Run from the repository root. The output contains public catalog facts only.
"""

import argparse
import json
import os
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

MEDIA = """id idMal isAdult title { romaji english native } format episodes genres
season seasonYear status startDate { year month day } siteUrl externalLinks { site url type }
relations { edges { relationType node { id type } } }"""
MEDIA_PAGE = """query($p:Int,$s:MediaSeason,$y:Int){Page(page:$p,perPage:50){
pageInfo{hasNextPage} media(type:ANIME,season:$s,seasonYear:$y,isAdult:false,sort:ID){FIELDS}}}""".replace(
    "FIELDS", MEDIA
)
EPISODES = """query($p:Int,$a:Int,$b:Int){Page(page:$p,perPage:50){pageInfo{hasNextPage}
airingSchedules(airingAt_greater:$a,airingAt_lesser:$b,sort:[TIME,ID]){
airingAt episode media{ id idMal isAdult format title{romaji english native} }}}}"""


def fetch(method, url, **kwargs):
    for attempt in range(6):
        response = requests.request(method, url, timeout=35, **kwargs)
        if response.status_code == 429 or response.status_code >= 500:
            time.sleep(max(2**attempt, int(response.headers.get("Retry-After", 4))))
            continue
        response.raise_for_status()
        return response.json()
    response.raise_for_status()


def pages(query, variables, key):
    result = []
    page = 1
    while True:
        reply = fetch(
            "POST",
            "https://graphql.anilist.co",
            json={"query": query, "variables": {**variables, "p": page}},
        )
        if reply.get("errors"):
            raise ValueError(reply["errors"])
        rows = reply["data"]["Page"]
        result.extend(rows[key])
        if not rows["pageInfo"]["hasNextPage"]:
            return result
        time.sleep(2.1)
        page += 1


def collect(year, season, start, end):
    roster = pages(MEDIA_PAGE, {"s": season.upper(), "y": year}, "media")
    episodes = pages(
        EPISODES,
        {"a": int(start.timestamp()) - 1, "b": int(end.timestamp())},
        "airingSchedules",
    )
    mal = []
    url = f"https://api.myanimelist.net/v2/anime/season/{year}/{season.lower()}"
    params = {
        "limit": 100,
        "fields": "alternative_titles,start_date,broadcast,media_type,num_episodes,nsfw",
    }
    while url:
        response = fetch(
            "GET",
            url,
            headers={"X-MAL-CLIENT-ID": os.environ["MAL_CLIENT_ID"]},
            params=params,
        )
        mal.extend(
            r["node"] for r in response["data"] if r["node"].get("nsfw") != "black"
        )
        url, params = response.get("paging", {}).get("next"), {}
    return dict(
        checked=datetime.now(timezone.utc).date().isoformat(),
        season=season,
        year=year,
        start=start.isoformat(),
        end=end.isoformat(),
        anilist=roster,
        mal=mal,
        episodes=[r for r in episodes if not r["media"]["isAdult"]],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("year", type=int)
    parser.add_argument("season", choices=["winter", "spring", "summer", "fall"])
    parser.add_argument("start", type=date.fromisoformat)
    parser.add_argument("end", type=date.fromisoformat, help="Exclusive UTC date")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")

    def midnight(day):
        return datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc)

    if args.end <= args.start:
        parser.error("end must follow start")
    result = collect(args.year, args.season, midnight(args.start), midnight(args.end))
    args.output.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    print({k: len(result[k]) for k in ("anilist", "mal", "episodes")})
