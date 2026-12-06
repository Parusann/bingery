# Catalog backfill

The production catalog lives on the Fly volume at `/data/bingery.db`. Deploying the application preserves that database. The daily broadcast import covers upcoming releases. The seasonal sync alone misses some international series, specials and streaming originals.

## Manual coverage pass

Download the latest published JSONL and minified JSON from the [cedya77 releases](https://github.com/cedya77/anime-offline-database/releases) and [athanasso releases](https://github.com/athanasso/anime-offline-database/releases). Compare their SHA-256 digests with the release assets. Build the compact transfer file on a workstation.

```sh
python scripts/backfill_catalog.py prepare anime-offline-database.jsonl anime-offline-database-minified.json --out catalog.jsonl.gz
```

Run the importer against an existing, initialized Bingery SQLite database. Omitting `--apply` previews the operation in a temporary local copy.

```sh
python scripts/backfill_catalog.py import catalog.jsonl.gz --database /data/bingery.db --apply --export-changes /data/catalog-attribution/open-data.jsonl.gz
```

The importer resolves stable title identifiers across providers. It commits in short batches, keeps existing watchlist IDs and catalog fields, and adds missing provider IDs and search aliases. It reports explicit entries, conflicting identifiers and possible duplicate editions separately. A repeated run resumes from the committed records. The public download is rebuilt from committed catalog contributions and contains only source-derived fields.

New records use the source's release data and known genres. Released titles use the source's arithmetic mean on its 1–10 scale when its statistics show more than one distinct rating. Unrated titles can still match by genre, tag, year or length. An English alias matching the Anime-Planet title slug can serve as the English display name. Matching terms from Bingery's existing tag vocabulary receive a uniform recommendation weight of 50.

For a specific verified AniList ID, use `python sync_anilist.py --ids 126403 156092 137667`. This fetches full title metadata, including the synopsis, posters and seasonal release data when available. Run it in the environment that owns the target database.

Check recent AniList additions back to the previous review because publisher announcements can precede the bulk releases. Match each edition against Bingery's external IDs, native names and aliases. Inspect the production or distributor announcement to distinguish the series from its trailer, film or next season. Keep ambiguous matches open and record the IDs. Verify the detail page, title search, similar picks and any dated announcement through the public API.

To fill missing formats and prequel relationships, export `[anilist_id, mal_id, id]` rows for titles without an `anime_edition` row to `missing.json`. The reader fetches non-adult AniList records. A partial source response leaves some titles for a later pass.

```sh
python scripts/catalog_details.py editions.jsonl --missing-ids missing.json
python scripts/apply_catalog_details.py /data/bingery.db editions.jsonl --missing-editions-only --preview
```

Review the counts, remove `--preview` to apply, then repeat the preview. Existing edition assignments provide the franchise for newly linked sequels. ID conflicts and cycles need editorial review.

## Reviewed descriptions and cover art

Store original spoiler-light summaries and their edition-specific sources in a dated manifest under `reports/catalog-editorial/`. For a music video with no standalone poster, record the publisher’s matching single artwork and its source page. Preview the manifest against the catalog on the database host.

```sh
python scripts/apply_catalog_editorial.py /data/bingery.db reports/catalog-editorial/2026-12-05.json
```

Add `--apply` to fill the empty fields. Every supplied provider ID must resolve to the same edition. A second preview should report zero changes. Check the updated fields through the public title API.

A record can also specify `themes` using Bingery's existing tag names. Use an edition-specific source that supports each theme. Newly added themes use the catalog's standard weight of 50. Existing ranks take precedence.
