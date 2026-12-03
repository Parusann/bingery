"""Fetch decision-making metadata from AniList by popularity, including prequel IDs."""

import argparse
import json
import time
from pathlib import Path
from season_roster import fetch

QUERY = """query($page:Int!){Page(page:$page,perPage:50){pageInfo{hasNextPage}
 media(type:ANIME,isAdult:false,sort:[POPULARITY_DESC,ID]){
 id idMal format description(asHtml:false) episodes genres title{romaji english}
 relations{edges{relationType node{id type}}}}}}"""

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--pages", type=int, default=50)
    p.add_argument(
        "--missing-ids",
        type=Path,
        help="JSON array of (AniList ID, MAL ID, local ID) rows",
    )
    args = p.parse_args()
    parent_file = (
        Path(__file__).resolve().parents[1] / "reports" / "catalog-edition-parents.json"
    )
    verified_parents = json.loads(parent_file.read_text(encoding="utf8"))
    ids = (
        list(
            dict.fromkeys(
                r[0] for r in json.loads(args.missing_ids.read_text()) if r[0]
            )
        )
        if args.missing_ids
        else []
    )
    query = (
        QUERY
        if not args.missing_ids
        else QUERY.replace("$page:Int!", "$page:Int!, $ids:[Int]").replace(
            "type:ANIME,", "type:ANIME,id_in:$ids,"
        )
    )
    with args.output.open("w", encoding="utf8") as dest:
        for page in range(
            1, (len(ids) + 49) // 50 + 1 if args.missing_ids else args.pages + 1
        ):
            variables = (
                {"page": 1, "ids": ids[(page - 1) * 50 : page * 50]}
                if args.missing_ids
                else {"page": page}
            )
            reply = fetch(
                "POST",
                "https://graphql.anilist.co",
                json={"query": query, "variables": variables},
            )
            data = reply["data"]["Page"]
            for m in data["media"]:
                edges = m.pop("relations")["edges"]
                m["parents"] = [
                    e["node"]["id"]
                    for e in edges
                    if e["relationType"] in {"PREQUEL", "PARENT"}
                    and e["node"]["type"] == "ANIME"
                ]
                if entry := verified_parents.get(str(m["id"])):
                    m["parents"] = entry["parents"]
                dest.write(json.dumps(m, ensure_ascii=False) + "\n")
            dest.flush()
            if not args.missing_ids and not data["pageInfo"]["hasNextPage"]:
                break
            time.sleep(2.3)
