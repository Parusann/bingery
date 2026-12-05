from datetime import datetime, timedelta, timezone
import secrets

from flask import Response, jsonify, request, url_for
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy.exc import IntegrityError

from models import CalendarSubscription, Anime, Episode, WatchlistEntry, db
from routes.schedule import schedule_bp, _dub_is_estimated, announced_releases
from utils.schedule_window import ENGLISH_SUB_SOURCES, window_rows_query


@schedule_bp.route("/schedule/subscription", methods=["PUT", "DELETE"])
@jwt_required()
def subscription():
    uid = int(get_jwt_identity())
    if request.method == "DELETE":
        CalendarSubscription.query.filter_by(user_id=uid).delete()
        db.session.commit()
        return "", 204
    lang = request.args.get("lang", "both")
    if lang not in ("sub", "dub", "both"):
        return jsonify(error="Choose a release track."), 400
    entry = db.session.get(CalendarSubscription, uid)
    if entry is None:
        entry = CalendarSubscription(user_id=uid, token=secrets.token_urlsafe(32))
        db.session.add(entry)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            entry = CalendarSubscription.query.filter_by(user_id=uid).one()
    path = url_for("schedule.calendar_feed", token=entry.token, lang=lang)
    response = jsonify(path=path)
    response.headers["Cache-Control"] = "private, no-store"
    return response


def ical_text(s):
    return (
        s.replace("\\", "\\\\")
        .replace("\r", "")
        .replace("\n", "\\n")
        .replace(",", "\\,")
        .replace(";", "\\;")
    )


def fold(line):
    parts, current, size = [], "", 0
    for ch in line:
        n = len(ch.encode("utf8"))
        if size + n > 75:
            parts.append(current)
            current, size = " ", 1
        current += ch
        size += n
    return "\r\n".join([*parts, current])


@schedule_bp.get("/schedule/feed/<token>.ics")
def calendar_feed(token):
    entry = CalendarSubscription.query.filter_by(token=token).first_or_404()
    lang = request.args.get("lang", "both")
    if lang not in ("sub", "dub", "both"):
        return jsonify(error="Invalid release track."), 400
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    ids = db.select(WatchlistEntry.anime_id).where(
        WatchlistEntry.user_id == entry.user_id,
        WatchlistEntry.status.in_(["watching", "plan_to_watch", "on_hold"]),
    )
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Bingery//Release calendar//EN",
        "CALSCALE:GREGORIAN",
        "X-WR-CALNAME:Bingery",
    ]
    for kind, field in (("sub", Episode.air_date_sub), ("dub", Episode.air_date_dub)):
        if lang not in ("both", kind):
            continue
        for ep, anime in window_rows_query(
            field, stamp - timedelta(days=7), stamp + timedelta(days=90)
        ).filter(Anime.id.in_(ids)):
            air = getattr(ep, field.key)
            title = anime.title_english or anime.title
            estimate = " (estimated)" if kind == "dub" and _dub_is_estimated(ep) else ""
            label = (
                "broadcast"
                if kind == "sub"
                and ep.sub_source not in ENGLISH_SUB_SOURCES
                else kind
            )
            if kind == "sub" and ep.sub_source == "broadcast_disputed":
                estimate = " (time provisional)"
            lines.extend(
                [
                    "BEGIN:VEVENT",
                    f"UID:{ep.anime_id}-{ep.episode_number}-{kind}@bingery",
                    f"DTSTAMP:{(ep.updated_at or stamp):%Y%m%dT%H%M%SZ}",
                    f"DTSTART:{air:%Y%m%dT%H%M%SZ}",
                    "SUMMARY:"
                    + ical_text(
                        f"{title} — Episode {ep.episode_number} ({label}){estimate}"
                    ),
                    "END:VEVENT",
                ]
            )
    if lang in ("both", "sub"):
        for release in announced_releases(
            stamp - timedelta(days=7),
            stamp + timedelta(days=90),
            ids,
            include_undated=False,
        ):
            number = release.get("episode", 1)
            day = release["date"].replace("-", "")
            lines.extend(
                [
                    "BEGIN:VEVENT",
                    f"UID:{release['id']}-{number}-sub@bingery",
                    f"DTSTAMP:{stamp:%Y%m%dT%H%M%SZ}",
                    f"DTSTART;VALUE=DATE:{day}",
                    "SUMMARY:"
                    + ical_text(
                        f"{release['title']} - Episode {number} (time pending)"
                    ),
                    "END:VEVENT",
                ]
            )
    lines.append("END:VCALENDAR")
    return Response(
        "\r\n".join(map(fold, lines)) + "\r\n",
        mimetype="text/calendar",
        headers={"Cache-Control": "private, no-store"},
    )
