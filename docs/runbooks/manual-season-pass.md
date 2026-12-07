# Manual season pass

Use this workflow when someone asks for a manual schedule pass. A full season includes premieres, continuing shows from earlier seasons, streaming-only releases, and eligible donghua. Review the current season through its last day even when preparing the next one.

## Collect the public baseline and source rosters

Set the UTC start and exclusive end to the quarter boundaries. Fetch both adjacent seasons when requested. Store working files outside the repository. Required credentials are the MAL client ID and AnimeSchedule API key in the existing environment or local .env. A rate-limited or missing source belongs in the report.

Run the snapshot on the database host. It exports public title and episode fields. For Fly, download it with `fly ssh sftp get`. Example for the fall/winter boundary:

```sh
python scripts/schedule_snapshot.py /data/bingery.db /tmp/baseline.gz 2026-09-01 2027-05-01
python scripts/season_roster.py 2026 fall 2026-10-01 2027-01-01 fall.json
python scripts/season_roster.py 2027 winter 2027-01-01 2027-04-01 winter.json
python scripts/season_timetables.py 2026-10-01 2027-04-01 timetables.json
```

## Resolve editions, dates and exceptions

For a correction published between full passes, supply a dated review containing the affected events, existing values, holds and any date-only decisions. Preview it with `python scripts/apply_season_review.py /data/bingery.db reports/season-review/2026-12-06.json`. Add `--apply` after checking the preview against the broadcaster. Verify the corrected episode numbers on the public calendar across the affected weeks.

1. Build an initial manifest using the command below without `--facts`. Start the official claims file as an empty array and the edition decisions file as an empty object. Compare AniList and MAL season rosters by external ID, including titles present on just one list. Check continuing releases using the episode feed. Reconcile MAL and AniList grouped seasons, cours, recap films and cumulative numbering against the local edition; identical names alone cannot establish a match.
2. Review every missing title, count overrun, duplicate slot and disagreement. Open the broadcaster, production site or licensed distributor. Check official streaming listings, language, territory, delays, hiatuses, recap weeks, batches and finales. A release at Japanese Thursday 24:30 is Friday 00:30 JST. Preserve known local release dates when the hour is unpublished. An original broadcast and an English simulcast can have different times.
3. Record official timestamp evidence with external ID, episode number, track, ISO timestamp with explicit offset, source and direct URL. Put date-only premieres in `official_dates` and dated later episodes in `date_only_episodes`. The dated examples under `reports/season-review/` show edition aliases, withheld placeholder runs and affected IDs. Where clocks disagree, explicitly document which feed was retained or withheld. Recheck any held broadcast before publishing a new date.
4. Fetch exact-ID metadata, generate the final manifest, and inspect its roster, events, holds and issues. Compare each evidence source and episode against the proposed change. For a missing AniList-only title, use the [catalog backfill](catalog-backfill.md), take a fresh snapshot and repeat the join. For a new MAL edition, put its ID in `new_mal`; the importer fetches and checks its metadata. Reassess stored totals before applying a provider's season split to an ongoing series.

```sh
python scripts/review_season.py --catalog baseline.gz --timetables timetables.json --decisions editions.json --official official.json --out initial.json fall.json winter.json
python scripts/season_facts.py --review initial.json --catalog baseline.gz --decisions editions.json --out facts.json fall.json winter.json
python scripts/review_season.py --catalog baseline.gz --timetables timetables.json --decisions editions.json --official official.json --facts facts.json --out reviewed.json fall.json winter.json
```

## Apply and verify

When an English dub pauses or a distributor releases only selected episodes, record the affected edition and episode range in `dub_projection_holds`. Include the publisher or episode-level evidence. The December 7 review shows both a finite pause and an open-ended selection. This withdraws synthetic times in that range and keeps sourced releases eligible. When a distributor announces a new cadence, revise the end of the range and include its former `last_episode` and `source_url` under `previous`.

Use an existing volume snapshot or make a fresh snapshot for the release. Upload the reviewed manifest, facts and decisions to the database host. The preview runs the same writes within a rolled-back transaction. The importer compares the reviewed baseline with the current row and keeps concurrent changes and stronger evidence.

```sh
python scripts/apply_season_review.py /data/bingery.db reviewed.json facts.json editions.json
python scripts/apply_season_review.py /data/bingery.db reviewed.json facts.json editions.json --apply
```

Investigate changed baselines and caps. Repeat the apply to verify zero additional inserts or time changes. Verify the public weekly API at both season boundaries and publication weeks, including a broadcast, an English subtitle, an English dub, an estimated date, a delay and a date-only announcement. Compare the API in UTC and a viewer timezone. Save the title ledger, unresolved discrepancies, source URLs and applied counts in a dated report. Keep invite records, watchlists and conversations out of these files. Published schedules change; the next manual pass starts from a fresh snapshot.
