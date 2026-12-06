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


def edition_values(record, parents, known_roots):
    aid = record["id"]
    root, visited = aid, set()
    while root not in known_roots and parents.get(root):
        if root in visited:
            return None
        visited.add(root)
        root = min(parents[root])
    title = record["title"]["english"] or record["title"]["romaji"] or ""
    starter = (
        record["format"] in ("TV", "ONA", "MOVIE")
        and not parents[aid]
        and not re.search(
            r"\b(?:season|part|cour)\s+(?:[2-9]|ii)\b|\b(?:2nd|3rd|[4-9]th) season\b",
            title, re.I,
        )
    )
    return FORMATS[record["format"]], starter, known_roots.get(root, root)


def fill_missing_editions(database, source, preview):
    """Import only missing edition rows, following existing franchise assignments."""
    db = sqlite3.connect(database.resolve().as_uri() + ("?mode=ro" if preview else "?mode=rw"),
                         uri=True, timeout=50)
    try:
        with source.open(encoding="utf8") as records:
            parents = {}
            for record in map(json.loads, records):
                if record["id"] in parents:
                    raise ValueError(f"Duplicate AniList edition {record['id']}")
                parents[record["id"]] = record["parents"]
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN" if preview else "BEGIN IMMEDIATE")
        catalog = {
            aid: (local, mal, root) for aid, local, mal, root in db.execute(
                "select a.anilist_id,a.id,a.mal_id,e.franchise from anime a "
                "left join anime_edition e on e.anime_id=a.id where a.anilist_id is not null"
            )
        }
        roots = {aid: root for aid, (_, _, root) in catalog.items() if root is not None}
        counts = dict(added=0, already_present=0, unresolved=0, unknown_format=0)
        with source.open(encoding="utf8") as records:
            for record in map(json.loads, records):
                aid = record["id"]
                if aid not in catalog:
                    counts["unresolved"] += 1
                    continue
                local, mal, root = catalog[aid]
                if root is not None:
                    counts["already_present"] += 1
                    continue
                if record.get("format") not in FORMATS:
                    counts["unknown_format"] += 1
                    continue
                values = edition_values(record, parents, roots)
                if values is None or (mal and record.get("idMal") and mal != record["idMal"]):
                    counts["unresolved"] += 1
                    continue
                if not preview:
                    db.execute("insert into anime_edition(anime_id,format,start_here,franchise) values(?,?,?,?)",
                               (local, *values))
                counts["added"] += 1
        if not preview:
            db.commit()
        return counts
    finally:
        db.close()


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
                    values = edition_values(r, parents, {})
                    if values is not None:
                        db.execute(
                            """insert into anime_edition(anime_id,format,start_here,franchise)
                            values(?,?,?,?) on conflict(anime_id) do update set format=excluded.format,
                            start_here=excluded.start_here,franchise=excluded.franchise""",
                            (anime_id, *values),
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
    parser.add_argument("--missing-editions-only", action="store_true",
                        help="Fill only missing format and franchise records.")
    parser.add_argument("--preview", action="store_true",
                        help="Preview a missing-editions-only pass without writing.")
    args = parser.parse_args()
    if not args.database.is_file():
        parser.error("Supply an existing database.")
    if args.missing_editions_only:
        print(fill_missing_editions(args.database, args.source, args.preview))
    elif args.preview:
        parser.error("--preview requires --missing-editions-only")
    else:
        apply(args.database, args.source)
