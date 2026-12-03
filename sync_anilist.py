"""
Full-catalog AniList sync script.

Drives a resumable, rate-limited, idempotent sync of the entire AniList anime
catalog by **chunking the query by `seasonYear`** (1960 to current+1). Within
each year, standard page-based pagination — no year has >5000 anime so we
never approach AniList's deep-page-offset cap at 5000. `state.last_page` is
repurposed as "last completed year"; resumes restart from `last_page + 1`.

Wall-clock for the full ~25k-anime catalog: ~10-30 minutes depending on
rate-limit retries.

Known gap: anime with `seasonYear: null` (rare; mostly unscheduled specials)
are not reachable via this query and remain unsynced.

Usage:
    python sync_anilist.py                    # default: --resume
    python sync_anilist.py --full             # start from year=1960
    python sync_anilist.py --resume           # continue from last_year + 1
    python sync_anilist.py --dry-run          # print what would be written
    python sync_anilist.py --max-pages 5      # cap total API calls (testing)
    python sync_anilist.py --since 2026-01-01 # incremental (best-effort)
    python sync_anilist.py --calendar         # discover recent and upcoming releases
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import Optional


# ─── Rate-limiting between pages ────────────────────────────────────────────
# AniList's documented limit is 90 req/min. We sleep 0.7s between page fetches
# to target ~85 req/min and leave headroom for retry-after on 429s.
PAGE_SLEEP_SECONDS = 0.7


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _airing_at_to_dt(airing_at: Optional[int]) -> Optional[datetime]:
    """Use naive UTC, matching Episode.air_date_sub after a database round-trip."""
    if airing_at is None:
        return None
    try:
        return datetime.fromtimestamp(int(airing_at), tz=timezone.utc).replace(tzinfo=None)
    except (TypeError, ValueError, OverflowError):
        return None


def _upsert_episode(
    anime_id: int,
    episode_number: int,
    air_date_sub: Optional[datetime],
    dry_run: bool = False,
) -> Optional["Episode"]:
    """Upsert one Episode row by (anime_id, episode_number). Returns the row
    (or None in dry-run). Caller is responsible for committing."""
    from models import db, Episode

    if episode_number is None or episode_number <= 0:
        return None

    if dry_run:
        return None

    existing = Episode.query.filter_by(
        anime_id=anime_id, episode_number=episode_number
    ).first()

    if existing:
        if air_date_sub is not None and existing.air_date_sub != air_date_sub and existing.sub_source not in ("official_sub","english_sub","official_broadcast","research_hold"):
            existing.air_date_sub = air_date_sub
            if not existing.sub_source:
                existing.sub_source = "anilist"
        return existing

    ep = Episode(
        anime_id=anime_id,
        episode_number=episode_number,
        air_date_sub=air_date_sub,
        sub_source="anilist",
    )
    db.session.add(ep)
    db.session.flush()
    return ep


def process_media_entry(media: dict, dry_run: bool = False) -> dict:
    """
    Upsert one normalized AniList media entry — both the Anime row and any
    Episode rows from its airingSchedule / nextAiringEpisode.

    Returns a small summary dict with counts (useful for tests + logging).
    """
    from models import db
    from utils.anilist import sync_anime_to_db

    summary = {
        "anilist_id": media.get("anilist_id"),
        "title": media.get("title"),
        "anime_created": False,
        "episodes_upserted": 0,
        "dry_run": dry_run,
    }

    if dry_run:
        schedule_nodes = media.get("airing_schedule") or []
        next_airing = media.get("next_airing_episode") or None
        summary["episodes_upserted"] = len(schedule_nodes) + (1 if next_airing else 0)
        return summary

    # 1. Upsert the Anime row (matches by anilist_id, then mal_id).
    anime = sync_anime_to_db(media)
    db.session.flush()  # need anime.id for FK
    summary["anime_id"] = anime.id

    # 2. Upsert episodes from the airingSchedule.
    schedule_nodes = media.get("airing_schedule") or []
    for node in schedule_nodes:
        ep_num = node.get("episode")
        air_dt = _airing_at_to_dt(node.get("airingAt"))
        ep = _upsert_episode(anime.id, ep_num, air_dt, dry_run=False)
        if ep is not None:
            summary["episodes_upserted"] += 1

    # 3. Upsert the nextAiringEpisode (often already covered by the schedule,
    #    but unique constraint handles the dedup).
    next_airing = media.get("next_airing_episode") or None
    if next_airing:
        ep_num = next_airing.get("episode")
        air_dt = _airing_at_to_dt(next_airing.get("airingAt"))
        ep = _upsert_episode(anime.id, ep_num, air_dt, dry_run=False)
        if ep is not None:
            summary["episodes_upserted"] += 1

    return summary


def _format_eta(seconds_remaining: float) -> str:
    if seconds_remaining < 0 or seconds_remaining != seconds_remaining:  # NaN
        return "?h ?m"
    hours = int(seconds_remaining // 3600)
    minutes = int((seconds_remaining % 3600) // 60)
    return f"{hours}h {minutes}m"


DEFAULT_END_YEAR_OFFSET = 1  # how many years past current year to include


def run_sync(
    client,
    start_year: int,
    end_year: int,
    max_pages: Optional[int] = None,
    dry_run: bool = False,
    since: Optional[datetime] = None,
    is_full: bool = False,
    sleep_seconds: float = PAGE_SLEEP_SECONDS,
    log: callable = print,
) -> dict:
    """
    Core sync loop chunking by seasonYear.

    Outer loop walks years from `start_year` to `end_year` inclusive. Inner
    loop paginates within each year (standard page-based, never deep enough
    to hit the 5000-offset wall since no year has >5000 anime). After
    completing all pages for a year, advances state.last_page (repurposed as
    "last completed year"). Pulled out into its own function so tests can
    drive it with a mocked client and no real sleeps.

    `max_pages` means "max total API calls" across all years (CLI compat).

    Returns a summary dict.
    """
    from models import db, get_or_create_sync_state

    state = get_or_create_sync_state()
    state.status = "running"
    state.last_run_at = _utcnow()
    state.error_message = None
    if not dry_run:
        db.session.commit()

    pages_processed = 0
    media_processed = 0
    episodes_processed = 0
    last_page_info: Optional[dict] = None
    last_year_seen: Optional[int] = None
    started = time.time()

    try:
        for year in range(start_year, end_year + 1):
            last_year_seen = year
            page = 1
            while True:
                if max_pages is not None and pages_processed >= max_pages:
                    log(f"Reached --max-pages={max_pages}, stopping.")
                    # Don't advance last_page; we didn't finish this year.
                    raise StopIteration

                if pages_processed > 0:
                    time.sleep(sleep_seconds)

                result = client.fetch_catalog_page(season_year=year, page=page)
                page_info = result["page_info"]
                last_page_info = page_info
                media_list = result["media"]

                page_media_count = 0
                page_episode_count = 0
                for media in media_list:
                    # Optional --since: skip if AniList updatedAt is older
                    # than the cutoff. Best-effort: AniList's fragment doesn't
                    # always expose updatedAt.
                    if since is not None:
                        raw_updated = (
                            media.get("updatedAt") or media.get("updated_at")
                        )
                        if raw_updated:
                            try:
                                up_dt = datetime.fromtimestamp(
                                    int(raw_updated), tz=timezone.utc
                                )
                                if up_dt < since:
                                    continue
                            except (TypeError, ValueError, OverflowError):
                                pass

                    summary = process_media_entry(media, dry_run=dry_run)
                    page_media_count += 1
                    page_episode_count += summary["episodes_upserted"]

                if not dry_run:
                    state.total_synced = (
                        (state.total_synced or 0) + page_media_count
                    )
                    db.session.commit()

                pages_processed += 1
                media_processed += page_media_count
                episodes_processed += page_episode_count

                # Progress every 10 API calls.
                if pages_processed % 10 == 0:
                    elapsed = time.time() - started
                    rate = media_processed / elapsed if elapsed > 0 else 0
                    # ETA based on remaining years assuming similar density.
                    years_done = year - start_year
                    years_left = max(0, end_year - year)
                    avg_per_year = (
                        media_processed / max(1, years_done) if years_done else 0
                    )
                    items_left = years_left * avg_per_year
                    eta_seconds = items_left / rate if rate > 0 else 0
                    log(
                        f"Year {year} page {page}, "
                        f"~{media_processed} anime synced, "
                        f"~{episodes_processed} episodes, "
                        f"ETA {_format_eta(eta_seconds)}"
                    )

                if not page_info.get("hasNextPage", False):
                    break

                page += 1

            # Year complete — advance state.last_page (= last completed year).
            if not dry_run:
                state.last_page = year
                db.session.commit()

    except StopIteration:
        # max_pages cap hit. Don't mark sync as failed.
        pass
    except KeyboardInterrupt:
        if not dry_run:
            state.status = "idle"
            db.session.commit()
        log("Interrupted by user (Ctrl-C). State saved.")
        raise
    except Exception as exc:
        if not dry_run:
            state.status = "error"
            state.error_message = f"{type(exc).__name__}: {exc}"
            db.session.commit()
        log(f"ERROR: {state.error_message if not dry_run else exc}")
        raise

    # Success path.
    if not dry_run:
        state.status = "idle"
        state.error_message = None
        if is_full:
            state.last_full_at = _utcnow()
        db.session.commit()

    return {
        "ok": True,
        "pages_processed": pages_processed,
        "media_processed": media_processed,
        "episodes_processed": episodes_processed,
        "last_year_completed": (
            (last_year_seen - 1) if last_year_seen and last_year_seen < end_year
            else last_year_seen
        ),
        "page_info": last_page_info,
        "dry_run": dry_run,
    }


# AniList MediaFormat enum values most likely to host `seasonYear: null` orphans.
ORPHAN_FORMATS = ("SPECIAL", "OVA", "ONA", "MUSIC", "TV_SHORT")
# Per AniList docs: deep page-based pagination caps out at offset 5000
# (page 100 with perPage=50). Bail at that page to avoid a server-side error.
MAX_PAGES_PER_FORMAT = 100


def _sync_media_page(media_list, dry_run):
    """Commit a completed page so CLI and scheduled runs survive teardown."""
    from models import db

    try:
        episodes = sum(
            process_media_entry(entry, dry_run=dry_run)["episodes_upserted"]
            for entry in media_list
        )
        if not dry_run:
            db.session.commit()
        return episodes
    except Exception:
        db.session.rollback()
        raise


def run_format_sync(
    client,
    media_format: str,
    *,
    max_pages: Optional[int] = None,
    dry_run: bool = False,
    sleep_seconds: float = PAGE_SLEEP_SECONDS,
    log: callable = print,
) -> dict:
    """Page through every anime of one AniList MediaFormat and upsert it.

    Counterpart to `run_sync` (which chunks by seasonYear). Used to reach
    entries with `seasonYear: null` — typically older SPECIAL / OVA / ONA /
    MUSIC entries that the year-chunker can never see. Idempotent: upserts
    by anilist_id so re-running just refreshes existing rows.

    Stops when AniList reports no more pages OR we hit the 5000-offset cap
    (page 100). Honors `--max-pages` for testing.
    """
    pages_processed = 0
    media_processed = 0
    episodes_processed = 0
    last_page_info: Optional[dict] = None
    started = time.time()

    page = 1
    while True:
        if max_pages is not None and pages_processed >= max_pages:
            log(f"Reached --max-pages={max_pages}, stopping.")
            break
        if page > MAX_PAGES_PER_FORMAT:
            log(
                f"Reached AniList deep-page cap (page {MAX_PAGES_PER_FORMAT}) "
                f"for format={media_format}. Stopping to avoid 5000-offset error."
            )
            break

        if pages_processed > 0:
            time.sleep(sleep_seconds)

        result = client.fetch_catalog_page_by_format(
            media_format=media_format, page=page
        )
        page_info = result["page_info"]
        last_page_info = page_info
        media_list = result["media"]

        page_episode_count = _sync_media_page(media_list, dry_run)

        pages_processed += 1
        media_processed += len(media_list)
        episodes_processed += page_episode_count

        if pages_processed % 10 == 0:
            elapsed = time.time() - started
            rate = media_processed / elapsed if elapsed > 0 else 0
            log(
                f"format={media_format} page {page}, "
                f"~{media_processed} anime processed, "
                f"~{episodes_processed} episodes, "
                f"rate {rate:.1f}/s"
            )

        if not page_info.get("hasNextPage", False):
            break
        page += 1

    return {
        "ok": True,
        "format": media_format,
        "pages_processed": pages_processed,
        "media_processed": media_processed,
        "episodes_processed": episodes_processed,
        "page_info": last_page_info,
        "dry_run": dry_run,
    }


def sync_ids(client, ids, dry_run=False) -> dict:
    """Backfill specific AniList media IDs.

    Fetches each id via client.get_anime() and upserts it through the same
    process_media_entry path the page-sync uses. Idempotent (upsert by
    anilist_id). Returns {"requested", "synced", "failed"}. A not-found or
    failed id is logged and skipped, not fatal.
    """
    from models import db

    requested = len(ids)
    synced = 0
    failed = 0
    for anilist_id in ids:
        try:
            media = client.get_anime(anilist_id)
        except Exception as exc:
            print(f"  id={anilist_id}: fetch failed: {type(exc).__name__}: {exc}")
            failed += 1
            continue
        if not media:
            print(f"  id={anilist_id}: not found on AniList")
            failed += 1
            continue
        process_media_entry(media, dry_run=dry_run)
        if not dry_run:
            db.session.commit()
        title = media.get("title") or media.get("title_romaji") or anilist_id
        print(f"  id={anilist_id}: {'(dry-run) ' if dry_run else ''}synced {title}")
        synced += 1
    print(
        f"--ids done: requested={requested} synced={synced} failed={failed} "
        f"dry_run={dry_run}"
    )
    return {"requested": requested, "synced": synced, "failed": failed}


def run_airing_sync(
    client,
    *,
    max_pages: Optional[int] = None,
    dry_run: bool = False,
    sleep_seconds: float = PAGE_SLEEP_SECONDS,
    log: callable = print,
) -> dict:
    """Page through currently-RELEASING anime and upsert each.

    Keeps airing / next-episode data fresh for the schedule without a full
    catalog walk. Idempotent (upserts by anilist_id). Honors --max-pages.
    """
    pages_processed = 0
    media_processed = 0
    episodes_processed = 0
    last_page_info: Optional[dict] = None
    started = time.time()

    page = 1
    while True:
        if max_pages is not None and pages_processed >= max_pages:
            log(f"Reached --max-pages={max_pages}, stopping.")
            break
        if page > MAX_PAGES_PER_FORMAT:
            log(
                f"Reached AniList deep-page cap (page {MAX_PAGES_PER_FORMAT}). "
                "Stopping to avoid 5000-offset error."
            )
            break

        if pages_processed > 0:
            time.sleep(sleep_seconds)

        result = client.fetch_airing_page(page=page)
        page_info = result["page_info"]
        last_page_info = page_info

        episodes_processed += _sync_media_page(result["media"], dry_run)
        media_processed += len(result["media"])

        pages_processed += 1

        if pages_processed % 10 == 0:
            elapsed = time.time() - started
            rate = media_processed / elapsed if elapsed > 0 else 0
            log(
                f"airing page {page}, ~{media_processed} anime, "
                f"~{episodes_processed} episodes, rate {rate:.1f}/s"
            )

        if not page_info.get("hasNextPage", False):
            break
        page += 1

    return {
        "ok": True,
        "pages_processed": pages_processed,
        "media_processed": media_processed,
        "episodes_processed": episodes_processed,
        "page_info": last_page_info,
        "dry_run": dry_run,
    }


def refresh_broadcast_calendar(client, *, dry_run=False, now=None):
    """Ingest published dates even when a show's local schedule has gone cold.

    Cover the previous, current and next Sunday-based weeks plus a day at
    either edge for viewers outside UTC. All pages share the same interval.
    Commit each completed page so retries safely replay partial imports.
    """
    from models import db

    midnight = (now or _utcnow()).astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    sunday = midnight - timedelta(days=(midnight.weekday() + 1) % 7)
    start = sunday - timedelta(days=8)
    end = sunday + timedelta(days=15)
    page = 1
    releases = 0
    titles = set()
    while True:
        media, has_next = client.fetch_calendar_page(int(start.timestamp()), int(end.timestamp()), page)
        try:
            for entry in media:
                process_media_entry(entry, dry_run=dry_run)
                titles.add(entry["anilist_id"])
                releases += len(entry["airing_schedule"])
            if not dry_run:
                db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        if not has_next:
            break
        page += 1
    return {"start": start.date().isoformat(), "end_exclusive": end.date().isoformat(),
            "pages": page, "titles": len(titles), "releases": releases}


def window_refresh(
    client,
    *,
    days_back: int = 21,
    days_forward: int = 28,
    max_ids: int = 60,
    dry_run: bool = False,
    rotation_day: Optional[int] = None,
) -> dict:
    """Resync the catalog entries the schedule window depends on.

    The standing anti-drift job: finished shows drop out of AniList's
    airing feed, so an airing-only sync can never flip their status to
    "Finished Airing" — that gap is how ghost shows built up. This cohort
    keys off OUR episode rows instead: every anime with a sub episode
    dated inside [today-days_back, today+days_forward], REGARDLESS of its
    stored status — a show wrongly marked finished is exactly the case
    where the serving guards silently hide real episodes, so it must be
    refreshed too, not skipped. Ordered longest-quiet first (a show whose
    newest window episode is weeks old is the likeliest to have drifted).
    Reuses sync_ids, so it is idempotent and rate-limit aware. Returns
    the sync_ids summary plus cohort accounting; when the cohort exceeds
    max_ids the cap is reported loudly, never silently.

    max_ids defaults to 60 because the admin endpoint runs this inside a
    gunicorn worker with --timeout 180 (Dockerfile): ~60 ids is ~100s
    worst-case at AniList's rate limits.

    When the cohort exceeds max_ids, half the budget goes to the
    longest-quiet head and the other half ROTATES through the rest by
    calendar day (rotation_day, default today's ordinal), so every cohort
    member is refreshed within ceil(tail / half-budget) daily runs. A plain
    head slice picked the same shows every day and starved the tail
    forever — and the tail is exactly where a stale-"airing" show with a
    future-dated ghost row sorts, so its status could never flip.
    """
    from datetime import timedelta

    from sqlalchemy import func
    from models import db, Anime, Episode

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    win_start = now - timedelta(days=days_back)
    win_end = now + timedelta(days=days_forward)

    rows = (
        db.session.query(Anime.anilist_id, func.max(Episode.air_date_sub))
        .join(Episode, Episode.anime_id == Anime.id)
        .filter(
            Episode.air_date_sub >= win_start,
            Episode.air_date_sub < win_end,
            Anime.anilist_id.isnot(None),
        )
        .group_by(Anime.anilist_id)
        .order_by(func.max(Episode.air_date_sub).asc())
        .all()
    )
    ids = [r[0] for r in rows]
    capped = len(ids) > max_ids
    rotation_offset = None
    if capped:
        head_n = max_ids // 2
        head, tail = ids[:head_n], ids[head_n:]
        rot_n = max_ids - head_n  # < len(tail) because the cohort is capped
        if rotation_day is None:
            rotation_day = now.date().toordinal()
        rotation_offset = (rotation_day * rot_n) % len(tail)
        rotated = (tail + tail)[rotation_offset:rotation_offset + rot_n]
        print(
            f"window-refresh: COVERAGE CAP max_ids={max_ids} — refreshing "
            f"{max_ids} of {len(ids)} cohort shows ({head_n} longest-quiet + "
            f"{rot_n} rotating from offset {rotation_offset} of {len(tail)}); "
            "the rest are covered by the next daily runs"
        )
        ids = head + rotated

    summary = sync_ids(client, ids, dry_run=dry_run)
    summary.update(
        {
            "cohort": len(rows),
            "refreshed": len(ids),
            "capped": capped,
            "rotation_offset": rotation_offset,
            "days_back": days_back,
            "days_forward": days_forward,
        }
    )
    print(
        f"window-refresh done: cohort={summary['cohort']} "
        f"refreshed={summary['refreshed']} failed={summary['failed']} "
        f"capped={capped} dry_run={dry_run}"
    )
    return summary


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Full-catalog AniList sync for Bingery."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--full",
        action="store_true",
        help="Start from id_greater=0 (re-scans entire catalog from scratch).",
    )
    mode.add_argument(
        "--resume",
        action="store_true",
        help=(
            "Continue from the max anilist_id currently in the DB (default). "
            "Idempotent: rows already present are upserted, not duplicated."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print what would be written; do not commit to the DB.",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=None,
        help=(
            "Cap how many fetch iterations this run processes (useful for "
            "testing). One iteration = up to 50 anime."
        ),
    )
    parser.add_argument(
        "--since",
        type=str,
        default=None,
        help=(
            "Incremental: skip anime whose AniList updatedAt is older than "
            "YYYY-MM-DD. Best-effort; AniList's fragment doesn't always "
            "expose updatedAt."
        ),
    )
    parser.add_argument(
        "--format",
        type=str,
        default=None,
        dest="media_format",
        metavar="FMT",
        help=(
            "Orphan-catcher mode: paginate by AniList MediaFormat instead of "
            "seasonYear. Use to reach entries with seasonYear=null (mostly "
            "SPECIAL / OVA / ONA / MUSIC / TV_SHORT). Repeatable via "
            "--all-orphan-formats."
        ),
    )
    parser.add_argument(
        "--all-orphan-formats",
        action="store_true",
        help=(
            "Run orphan-catcher mode across every format likely to host "
            f"seasonYear=null entries: {', '.join(ORPHAN_FORMATS)}."
        ),
    )

    parser.add_argument(
        "--ids",
        type=int,
        nargs="+",
        metavar="ANILIST_ID",
        help=(
            "Backfill specific AniList media IDs (space-separated), e.g. "
            "--ids 137667 156092. Fetches each by id and upserts it."
        ),
    )
    parser.add_argument(
        "--airing",
        action="store_true",
        help=(
            "Refresh currently-RELEASING anime (airing / next-episode data) for "
            "the schedule. Cheap and bounded; intended to run daily."
        ),
    )
    parser.add_argument(
        "--window",
        action="store_true",
        help=(
            "Anti-drift refresh: resync every anime with a sub episode "
            "near today, whatever its stored status (the window cohort). "
            "Unlike --airing, this catches shows that FINISHED and dropped "
            "out of the airing feed. Intended to run daily via the admin "
            "endpoint (mode=window)."
        ),
    )

    parser.add_argument("--calendar", action="store_true",
                        help="Import all published AniList releases for last, this and next week.")
    args = parser.parse_args(argv)

    # Default behavior with no mode flag: resume.
    if not args.full and not args.resume:
        args.resume = True

    since_dt: Optional[datetime] = None
    if args.since:
        try:
            since_dt = datetime.strptime(args.since, "%Y-%m-%d").replace(
                tzinfo=timezone.utc
            )
        except ValueError:
            print(f"ERROR: --since must be YYYY-MM-DD (got {args.since!r})")
            return 2

    if args.max_pages is not None and args.max_pages <= 0:
        print(f"--max-pages={args.max_pages}: nothing to do, exiting cleanly.")
        return 0

    # Initialize Flask app context (the standard pattern used elsewhere).
    from app import create_app
    from models import get_or_create_sync_state
    from utils.anilist import AniListClient

    app = create_app()
    ctx = app.app_context()
    ctx.push()

    try:
        if args.calendar:
            print(refresh_broadcast_calendar(AniListClient(), dry_run=args.dry_run))
            return 0
        # ── Targeted backfill branch: --ids ─────────────────────────────────
        if args.ids:
            from utils.anilist import AniListClient as _AniListClient
            client = _AniListClient()
            summary = sync_ids(client, args.ids, dry_run=args.dry_run)
            return 0 if summary["failed"] < summary["requested"] else 1
        # ── Schedule-window anti-drift branch: --window ─────────────────────
        if args.window:
            from utils.anilist import AniListClient as _AniListClient
            summary = window_refresh(_AniListClient(), dry_run=args.dry_run)
            return 0 if summary["failed"] < max(summary["requested"], 1) else 1
        # ── Airing-refresh branch: --airing ─────────────────────────────────
        if args.airing:
            from utils.anilist import AniListClient as _AniListClient
            summary = run_airing_sync(
                _AniListClient(), max_pages=args.max_pages or 10, dry_run=args.dry_run
            )
            print(
                f"--airing done: pages={summary['pages_processed']} "
                f"anime={summary['media_processed']} dry_run={args.dry_run}"
            )
            return 0

        # ── Orphan-catcher branch: --format / --all-orphan-formats ──────────
        if args.media_format or args.all_orphan_formats:
            if args.media_format and args.all_orphan_formats:
                print(
                    "ERROR: --format and --all-orphan-formats are mutually exclusive."
                )
                return 2
            formats = (
                [args.media_format] if args.media_format else list(ORPHAN_FORMATS)
            )
            from utils.anilist import AniListClient as _AniListClient
            client = _AniListClient()
            total_media = 0
            total_pages = 0
            for fmt in formats:
                print(f"Starting orphan-catcher: format={fmt}, dry_run={args.dry_run}")
                try:
                    summary = run_format_sync(
                        client,
                        media_format=fmt,
                        max_pages=args.max_pages,
                        dry_run=args.dry_run,
                    )
                except KeyboardInterrupt:
                    return 130
                except Exception as exc:
                    print(f"FATAL ({fmt}): {type(exc).__name__}: {exc}")
                    return 1
                print(
                    f"  done. format={fmt} pages={summary['pages_processed']} "
                    f"anime={summary['media_processed']} "
                    f"episodes={summary['episodes_processed']} "
                    f"dry_run={summary['dry_run']}"
                )
                total_media += summary["media_processed"]
                total_pages += summary["pages_processed"]
            print(
                f"All formats done. total_pages={total_pages} "
                f"total_anime={total_media} dry_run={args.dry_run}"
            )
            return 0

        # AniList's catalog starts circa 1917 (silent-era specials). We start
        # from 1960 — the practical "modern anime" floor; anything earlier is
        # vanishingly rare and AniList coverage is spotty there.
        FIRST_YEAR = 1960
        end_year = datetime.now(timezone.utc).year + DEFAULT_END_YEAR_OFFSET

        if args.full:
            start_year = FIRST_YEAR
        else:
            # Resume from the year AFTER the last completed year. state.last_page
            # is repurposed as "last completed year".
            state = get_or_create_sync_state()
            last_done = state.last_page or 0
            if last_done < FIRST_YEAR:
                start_year = FIRST_YEAR
            else:
                start_year = last_done + 1

        if start_year > end_year:
            print(
                f"Already synced through {start_year - 1} (end_year={end_year}). "
                "Use --full to re-sync from scratch."
            )
            return 0

        print(
            f"Starting AniList sync. years={start_year}-{end_year}, "
            f"dry_run={args.dry_run}"
        )

        client = AniListClient()
        try:
            summary = run_sync(
                client,
                start_year=start_year,
                end_year=end_year,
                max_pages=args.max_pages,
                dry_run=args.dry_run,
                since=since_dt,
                is_full=args.full,
            )
        except KeyboardInterrupt:
            return 130
        except Exception as exc:
            print(f"FATAL: {type(exc).__name__}: {exc}")
            return 1

        print(
            f"Done. API_calls={summary['pages_processed']}, "
            f"anime={summary['media_processed']}, "
            f"episodes={summary['episodes_processed']}, "
            f"last_year_completed={summary['last_year_completed']}, "
            f"dry_run={summary['dry_run']}"
        )
        return 0
    finally:
        ctx.pop()


if __name__ == "__main__":
    sys.exit(main())
