"""Prepare licensed anime snapshots locally, then add their missing titles to Bingery SQLite."""
import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
import gzip
import hashlib
import itertools
import json
import math
from pathlib import Path
import re
import sqlite3
import tempfile
from urllib.parse import urlsplit


# Only title-level anime identifiers participate in matching. Movie/TV aggregators
# sometimes assign all seasons the same series ID.
PROVIDERS = {
    "anilist.co": r"/anime/(\d+)", "myanimelist.net": r"/anime/(\d+)",
    "anidb.net": r"/anime/(\d+)", "kitsu.app": r"/anime/(\d+)",
    "livechart.me": r"/anime/(\d+)", "anisearch.com": r"/anime/(\d+)",
    "anime-planet.com": r"/anime/([\w%-]+)",
    "animenewsnetwork.com": r"/encyclopedia/anime\.php\?id=(\d+)",
}
HARD_TAGS = {"hentai", "pornography", "erotica", "plot with porn", "explicit sex", "erotic torture"}
SOFT_TAGS = {"ecchi", "ecchi (nudity)", "adult audience only", "borderline porn", "eroticism"}
STATUS = {"FINISHED": "Finished Airing", "ONGOING": "Currently Airing", "UPCOMING": "Upcoming"}
TAG_EQUIVALENTS = {"science fiction": "sci-fi"}


def prepare(files, output):
    """Convert bulk JSON to a stream so the production importer uses bounded memory."""
    with gzip.open(output, "wt", encoding="utf-8") as dest:
        for path in files:
            with path.open(encoding="utf-8") as src:
                if path.suffix == ".jsonl":
                    metadata = json.loads(next(src))
                    records = map(json.loads, src)
                else:
                    metadata = json.load(src)
                    records = metadata.pop("data")
                header = {k: metadata[k] for k in ("repository", "license", "lastUpdate")}
                with path.open("rb") as binary:
                    header["sha256"] = hashlib.file_digest(binary, "sha256").hexdigest()
                dest.write(json.dumps({"snapshot": header}) + "\n")
                for row in records:
                    # Related titles and cross-media links cannot establish identity.
                    fields = ("sources", "title", "animeSeason", "picture", "episodes",
                              "status", "score", "studios", "synonyms", "tags")
                    dest.write(json.dumps({k: row[k] for k in fields if k in row},
                                          ensure_ascii=False, separators=(",", ":")) + "\n")


def identifiers(sources):
    refs = {}
    for url in sources:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").removeprefix("www.")
        if host not in PROVIDERS:
            continue
        path = parsed.path.rstrip("/") + ("?" + parsed.query if parsed.query else "")
        match = re.fullmatch(PROVIDERS[host], path)
        if match:
            refs.setdefault(host, set()).add(match.group(1))
    if not refs:
        # These two databases sometimes combine multiple seasons. Only use
        # their anime-specific IDs when there is no better identifier.
        for url in sources:
            match = re.fullmatch(r"https://(simkl\.com)/anime/(\d+)|https://(animecountdown\.com)/(\d+)", url)
            if match:
                host, value = match.group(1, 2) if match[1] else match.group(3, 4)
                refs.setdefault(host, set()).add(value)
    return refs


def catalog_score(row):
    # The snapshot has no vote counts. Identical summary statistics can come
    # from a single vote, including 10/10 predictions for unreleased titles.
    if row.get("status") not in {"FINISHED", "ONGOING"}:
        return None
    stats = row.get("score") or {}
    values = [v for v in stats.values() if isinstance(v, (int, float)) and math.isfinite(v)]
    mean = stats.get("arithmeticMean")
    if mean in values and 1 <= mean <= 10 and max(values) - min(values) > 0.000001:
        return round(mean, 2)
    return None


SCHEMA = """
CREATE TABLE IF NOT EXISTS catalog_external_id (
    ref TEXT PRIMARY KEY, anime_id INTEGER NOT NULL REFERENCES anime(id)
);
CREATE INDEX IF NOT EXISTS ix_catalog_external_anime ON catalog_external_id(anime_id);
CREATE TABLE IF NOT EXISTS catalog_contribution (
    id INTEGER PRIMARY KEY, snapshot TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS catalog_snapshot (digest TEXT PRIMARY KEY, metadata TEXT NOT NULL);
"""


class CatalogImport:
    def __init__(self, db, blocked, restricted):
        self.db = db
        self.blocked = blocked
        self.restricted = restricted
        self.genres = {n.casefold(): (i, n) for i, n in db.execute("SELECT id,name FROM genre")}
        self.tags = {n.casefold(): (i, n) for i, n in db.execute("SELECT id,name FROM tags")}

    def add(self, row, snapshot):
        refs = identifiers(row["sources"])
        if not refs:
            return "no_stable_id"
        if any(len(refs.get(host, ())) > 1 for host in ("anilist.co", "myanimelist.net")):
            return "ambiguous_ids"
        refs = {host: next(iter(ids)) for host, ids in refs.items() if len(ids) == 1}
        if not refs:
            return "ambiguous_ids"
        keys = sorted(host + "/" + value for host, value in refs.items())
        aid = int(refs["anilist.co"]) if "anilist.co" in refs else None
        mid = int(refs["myanimelist.net"]) if "myanimelist.net" in refs else None
        slots = ",".join("?" for _ in keys)
        matched = {r[0] for r in self.db.execute(
            f"SELECT anime_id FROM catalog_external_id WHERE ref IN ({slots})", keys)}
        matched.update(r[0] for r in self.db.execute(
            "SELECT id FROM anime WHERE anilist_id=? OR mal_id=?", (aid, mid)))
        if len(matched) > 1:
            return "conflicting_records"
        title = (row.get("title") or "").strip()
        if not title or len(title) > 300:
            return "invalid_title"
        tags = {tag.casefold() for tag in row.get("tags", [])}
        if self.blocked.intersection(keys):
            return "explicit"
        year = (row.get("animeSeason") or {}).get("year") or None
        change = {}
        created = not matched
        if matched:
            anime_id, = matched
            old = self.db.execute(
                "SELECT anilist_id,mal_id,title,title_english,title_japanese FROM anime WHERE id=?",
                (anime_id,)).fetchone()
            if (aid and old[0] and aid != old[0]) or (mid and old[1] and mid != old[1]):
                return "conflicting_records"
            names = old[2:]
            if (aid and not old[0]) or (mid and not old[1]):
                self.db.execute("UPDATE anime SET anilist_id=coalesce(anilist_id,?), "
                                "mal_id=coalesce(mal_id,?) WHERE id=?", (aid, mid, anime_id))
                change["linked_ids"] = {"anilist": aid, "mal": mid}
        else:
            # Records with disjoint provider coverage can still be the same edition.
            # Preserve ambiguous titles for review rather than introducing another card.
            if self.db.execute("SELECT 1 FROM anime WHERE title=? AND year IS ? "
                               "AND (anilist_id IS NULL OR ? IS NULL) "
                               "AND (mal_id IS NULL OR ? IS NULL) LIMIT 1",
                               (title, year, aid, mid)).fetchone():
                return "possible_duplicate"
            season = (row.get("animeSeason") or {}).get("season", "").lower()
            picture = row.get("picture") or ""
            slug = refs.get("anime-planet.com")
            english = next((s for s in row.get("synonyms", []) if len(s) <= 300 and s.isascii()
                            and re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") == slug), None)
            fields = {
                "anilist_id": aid, "mal_id": mid, "title": title, "title_english": english, "year": year,
                "season": season if season in {"spring","summer","fall","winter"} else None,
                "episodes": row.get("episodes") or None, "status": STATUS.get(row.get("status"), "Unknown"),
                "studio": next(iter(row.get("studios") or []), None),
                "image_url": picture if picture.startswith("https://") else None,
                "api_score": catalog_score(row),
            }
            now = datetime.now(timezone.utc).replace(tzinfo=None).isoformat(" ")
            anime_id = self.db.execute(
                f"INSERT INTO anime ({','.join(fields)},created_at,updated_at,synopsis) "
                f"VALUES ({','.join('?' for _ in fields)},?,?,'')", (*fields.values(), now, now)).lastrowid
            names = (title, english)
            change["anime"] = fields
            genre_names = tags | {TAG_EQUIVALENTS[t] for t in tags if t in TAG_EQUIVALENTS}
            if self.restricted.intersection(keys):
                genre_names.add("ecchi")
            genres = [self.genres[t] for t in sorted(genre_names & self.genres.keys())]
            self.db.executemany("INSERT INTO anime_genres(anime_id,genre_id) VALUES (?,?)",
                                [(anime_id, gid) for gid, _ in genres])
            change["genres"] = [name for _, name in genres]
            # Boolean source tags have no provider rank. Give them a uniform
            # moderate weight within Bingery's existing similarity vocabulary.
            signal_names = (tags & self.tags.keys()) - self.genres.keys()
            signals = [self.tags[t] for t in sorted(signal_names)]
            self.db.executemany("INSERT INTO anime_tags(anime_id,tag_id,rank) VALUES (?,?,50)",
                                [(anime_id, tid) for tid, _ in signals])
            change["tags_at_weight_50"] = [name for _, name in signals]

        known = {s.casefold() for s in names if s}
        known.update(s.casefold() for s, in self.db.execute(
            "SELECT title FROM anime_title_alias WHERE anime_id=?", (anime_id,)))
        added = []
        for name in [title, *(row.get("synonyms") or [])]:
            name = name.strip()
            if 0 < len(name) <= 300 and name.casefold() not in known:
                added.append(name)
                known.add(name.casefold())
        self.db.executemany("INSERT INTO anime_title_alias(anime_id,title) VALUES (?,?)",
                            [(anime_id, name) for name in added])
        if added:
            change["aliases"] = added
        new_refs = [key for key in keys if self.db.execute(
            "INSERT OR IGNORE INTO catalog_external_id(ref,anime_id) VALUES (?,?)",
            (key, anime_id)).rowcount]
        if new_refs:
            change["new_refs"] = new_refs
        if change:
            change["identifiers"] = keys
            self.db.execute("INSERT INTO catalog_contribution(snapshot,payload) VALUES (?,?)",
                            (snapshot, json.dumps(change, ensure_ascii=False, separators=(",", ":"))))
        return "created" if created else "matched"


def run_import(db, bundle):
    # Resolve content flags from both snapshots before publishing any entry.
    blocked, restricted = set(), set()
    with gzip.open(bundle, "rt", encoding="utf-8") as src:
        for row in map(json.loads, src):
            tags = {t.casefold() for t in row.get("tags", [])}
            if not tags.intersection(HARD_TAGS | SOFT_TAGS):
                continue
            target = blocked if tags & HARD_TAGS else restricted
            for host, ids in identifiers(row["sources"]).items():
                if len(ids) == 1:
                    target.add(host + "/" + next(iter(ids)))
    db.executescript(SCHEMA)
    importer = CatalogImport(db, blocked, restricted)
    counts = Counter()
    snapshot = None
    with gzip.open(bundle, "rt", encoding="utf-8") as src:
        rows = map(json.loads, src)
        while batch := list(itertools.islice(rows, 75)):
            with db:
                db.execute("BEGIN IMMEDIATE")
                for row in batch:
                    if "snapshot" in row:
                        metadata = row["snapshot"]
                        snapshot = metadata["sha256"]
                        db.execute("INSERT OR IGNORE INTO catalog_snapshot VALUES (?,?)",
                                   (snapshot, json.dumps(metadata)))
                    elif snapshot is not None:
                        counts[importer.add(row, snapshot)] += 1
                    else:
                        raise ValueError("Missing source snapshot header")
    return counts


def export_changes(db, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".partial")
    with gzip.open(tmp, "wt", encoding="utf-8") as out:
        metadata = [json.loads(row[0]) for row in db.execute("SELECT metadata FROM catalog_snapshot ORDER BY rowid")]
        out.write(json.dumps({"sources": metadata, "license": "ODbL-1.0; database contents under DbCL-1.0"}) + "\n")
        for snapshot, payload in db.execute("SELECT snapshot,payload FROM catalog_contribution ORDER BY id"):
            out.write('{"snapshot":' + json.dumps(snapshot) + ',"change":' + payload + '}\n')
    tmp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    prep = modes.add_parser("prepare")
    prep.add_argument("sources", type=Path, nargs="+")
    prep.add_argument("--out", required=True, type=Path)
    fill = modes.add_parser("import")
    fill.add_argument("bundle", type=Path)
    fill.add_argument("--database", required=True, type=Path)
    fill.add_argument("--apply", action="store_true")
    fill.add_argument("--export-changes", type=Path)
    args = parser.parse_args()
    if args.action == "prepare":
        prepare(args.sources, args.out)
        return
    if not args.database.is_file():
        parser.error("Specify an existing Bingery SQLite database")
    if args.export_changes and not args.apply:
        parser.error("--export-changes requires --apply")
    with tempfile.TemporaryDirectory() as scratch, closing(sqlite3.connect(
            args.database if args.apply else Path(scratch) / "preview.db", timeout=90)) as db:
        if not args.apply:
            with closing(sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True)) as original:
                original.backup(db)
        db.execute("PRAGMA foreign_keys=ON")
        counts = run_import(db, args.bundle)
        if args.export_changes:
            export_changes(db, args.export_changes)
        print(json.dumps(dict(applied=args.apply, counts=counts), sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
