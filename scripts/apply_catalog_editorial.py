"""Apply reviewed catalog descriptions and artwork to empty fields of exact editions."""

import argparse
import json
import sqlite3
from collections import Counter
from pathlib import Path


def apply(connection, records):
    counts = Counter()
    seen = set()
    for record in records:
        # Require every supplied external identifier to resolve to the same edition.
        ids = []
        for key in ("anilist_id", "mal_id"):
            if record.get(key):
                matches = connection.execute(f"select id from anime where {key}=?", (record[key],)).fetchall()
                if len(matches) != 1:
                    raise ValueError(f"Unresolved {key} for {record['title']}")
                ids.extend(matches)
        if ref := record.get("external_ref"):
            match = connection.execute("select anime_id from catalog_external_id where ref=?", (ref,)).fetchone()
            if not match:
                raise ValueError(f"Unknown catalog reference {ref}")
            ids.append(match)
        if len(set(ids)) != 1:
            raise ValueError(f"Ambiguous edition for {record['title']}")
        anime_id = ids[0][0]
        if anime_id in seen:
            raise ValueError(f"Duplicate editorial entry for {record['title']}")
        seen.add(anime_id)
        synopsis = (record.get("synopsis") or "").strip()
        themes = record.get("themes", [])
        if not record["source"].startswith("https://") or not (synopsis or themes):
            raise ValueError(f"Missing editorial evidence for {record['title']}")
        if record.get("cover") and not all(record[k].startswith("https://") for k in ("cover", "cover_source")):
            raise ValueError(f"Invalid cover or source for {record['title']}")
        for field, value in (("synopsis", synopsis or None), ("image_url", record.get("cover")), ("year", record.get("year"))):
            if value is None:
                continue
            counts[field] += connection.execute(
                f"update anime set {field}=?, updated_at=CURRENT_TIMESTAMP "
                f"where id=? and nullif(trim({field}), '') is null", (value, anime_id)
            ).rowcount
        for theme in themes:
            tag = connection.execute("select id from tags where name=?", (theme,)).fetchone()
            if not tag:
                raise ValueError(f"Unknown catalog theme {theme}")
            counts["themes"] += connection.execute(
                "insert into anime_tags(anime_id,tag_id,rank) values(?,?,50) "
                "on conflict(anime_id,tag_id) do nothing", (anime_id, tag[0]),
            ).rowcount
    return dict(counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    records = json.loads(args.manifest.read_text(encoding="utf8"))
    db = sqlite3.connect(args.database.resolve().as_uri() + "?mode=rw", uri=True, timeout=30)
    try:
        db.execute("begin immediate")
        counts = apply(db, records)
        if args.apply:
            db.commit()
        else:
            db.rollback()
        print("Applied" if args.apply else "Preview", counts)
    finally:
        db.close()
