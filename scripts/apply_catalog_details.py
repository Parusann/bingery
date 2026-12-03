"""Fill catalog gaps and group editions using AniList's explicit anime relations."""

import argparse
from itertools import islice
import html
import json
import re
import sqlite3
from pathlib import Path

FORMATS = {
    "TV": "TV",
    "TV_SHORT": "TV Short",
    "MOVIE": "Movie",
    "SPECIAL": "Special",
    "OVA": "OVA",
    "ONA": "ONA",
    "MUSIC": "Music",
}


def apply(database, source):
    db = sqlite3.connect(database, timeout=50)
    db.execute("PRAGMA foreign_keys=ON")
    with source.open(encoding="utf8") as records:
        parents = {r["id"]: r["parents"] for r in map(json.loads, records)}
    counts = dict(editions=0, summaries=0, genres=0, episodes=0)
    with source.open(encoding="utf8") as records:
        while batch := list(islice(map(json.loads, records), 100)):
            with db:
                for r in batch:
                    aid = r["id"]
                    match = db.execute(
                        "select id,synopsis,episodes from anime where anilist_id=?",
                        (aid,),
                    ).fetchone()
                    if not match or r.get("format") not in FORMATS:
                        continue
                    anime_id, synopsis, episodes = match
                    root, visited = aid, set()
                    while parents.get(root) and root not in visited:
                        visited.add(root)
                        root = min(parents[root])
                    title = r["title"]["english"] or r["title"]["romaji"] or ""
                    starter = (
                        r["format"] in ("TV", "ONA", "MOVIE")
                        and not parents[aid]
                        and not re.search(
                            r"\b(?:season|part|cour)\s+(?:[2-9]|ii)\b|\b(?:2nd|3rd|[4-9]th) season\b",
                            title,
                            re.I,
                        )
                    )
                    db.execute(
                        """insert into anime_edition(anime_id,format,start_here,franchise)
                  values(?,?,?,?) on conflict(anime_id) do update set format=excluded.format,
                  start_here=excluded.start_here,franchise=excluded.franchise""",
                        (anime_id, FORMATS[r["format"]], starter, root),
                    )
                    counts["editions"] += 1
                    if not (synopsis or "").strip() and r.get("description"):
                        description = html.unescape(
                            re.sub("<[^>]+>", " ", r["description"]).strip()
                        )
                        # The opening paragraph supplies a premise. Do not copy spoiler markup or endnotes.
                        premise = re.split(
                            r"\n\s*\n|~!|\(Source:|\[Written by", description
                        )[0].strip()
                        if premise:
                            db.execute(
                                "update anime set synopsis=? where id=?",
                                (premise, anime_id),
                            )
                            counts["summaries"] += 1
                    if not episodes and r.get("episodes"):
                        db.execute(
                            "update anime set episodes=? where id=?",
                            (r["episodes"], anime_id),
                        )
                        counts["episodes"] += 1
                    for name in r.get("genres", []):
                        db.execute(
                            "insert into genre(name,category) values(?,'standard') on conflict(name) do nothing",
                            (name,),
                        )
                        counts["genres"] += db.execute(
                            """insert or ignore into anime_genres(anime_id,genre_id)
                       select ?,id from genre where name=?""",
                            (anime_id, name),
                        ).rowcount
    db.close()
    print(counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    if not args.database.is_file():
        parser.error("Supply an existing database.")
    apply(args.database, args.source)
