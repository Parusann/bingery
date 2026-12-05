"""Collect dated publisher timetables, release exceptions and exact provider IDs."""

import argparse
import json
import os
import time
from datetime import date, timedelta
from pathlib import Path
import requests
from dotenv import load_dotenv

BASE = "https://animeschedule.net/api/v3"


def collect(start, end):
    session = requests.Session()
    session.headers.update(
        {"Authorization": "Bearer " + os.environ["ANIMESCHEDULE_API_KEY"]}
    )

    def read(path, params=None):
        for attempt in range(5):
            response = session.get(BASE + path, params=params, timeout=30)
            if response.status_code == 404:
                return None
            if response.status_code == 429 or response.status_code >= 500:
                time.sleep(max(3, int(response.headers.get("retry-after", 5))))
                continue
            response.raise_for_status()
            time.sleep(0.4)
            return response.json()
        response.raise_for_status()

    week = start - timedelta(days=start.weekday())
    rows, missing, routes = [], [], {}
    while week < end:
        year, num, _ = week.isocalendar()
        for track in ["raw", "sub", "dub"]:
            result = read("/timetables/" + track, {"year": year, "week": num})
            if result is None:
                missing.append([year, num, track])
                continue
            for r in result:
                # The English sub timetable includes original broadcasts as
                # fallbacks. The actual release language is on each row.
                if r.get("airType") != track:
                    continue
                if (
                    not start.isoformat()
                    <= r.get("episodeDate", "")[:10]
                    < end.isoformat()
                ):
                    continue
                rows.append(
                    {
                        k: r.get(k)
                        for k in (
                            "route",
                            "title",
                            "episodeNumber",
                            "episodeDate",
                            "airingStatus",
                            "status",
                            "delayedFrom",
                            "delayedUntil",
                            "delayedText",
                        )
                    }
                    | {"track": track}
                )
                routes[r["route"]] = None
        week += timedelta(days=7)
    for slug in routes:
        if not slug or "/" in slug:
            continue
        d = read("/anime/" + slug)
        if d:
            routes[slug] = {
                k: d.get(k)
                for k in (
                    "websites",
                    "title",
                    "names",
                    "premier",
                    "dubPremier",
                    "subPremier",
                    "episodeOverrides",
                    "subEpisodeOverrides",
                    "dubEpisodeOverrides",
                    "status",
                    "episodes",
                )
            }
    return {"rows": rows, "titles": routes, "unpublished": missing}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("start", type=date.fromisoformat)
    parser.add_argument("end", type=date.fromisoformat)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    data = collect(args.start, args.end)
    args.output.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
    print(
        len(data["rows"]),
        "listings;",
        len(data["titles"]),
        "title dossiers;",
        len(data["unpublished"]),
        "unpublished track-weeks",
    )
