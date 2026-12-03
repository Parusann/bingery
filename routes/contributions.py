"""Voluntary examples for a future Bingery model and private title preferences."""

from datetime import datetime, timezone
import re

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy import insert, literal, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.dialects.postgresql import insert as pg_insert

from models import (
    db,
    Anime,
    TrainingConsent,
    GuideExample,
    PickOutcome,
    TitlePreference,
    WatchlistEntry,
)

bp = Blueprint("contributions", __name__, url_prefix="/api/taste")
CONSENT_VERSION = "guide-examples-v1"


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def upsert(model, keys, values):
    maker = pg_insert if db.engine.dialect.name == "postgresql" else sqlite_insert
    statement = maker(model).values(**keys, **values)
    db.session.execute(
        statement.on_conflict_do_update(index_elements=list(keys), set_=values)
    )


@bp.route("/contributions", methods=["GET", "PUT"])
@jwt_required()
def contributions():
    uid = int(get_jwt_identity())
    if request.method == "PUT":
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not isinstance(data.get("enabled"), bool):
            return jsonify(error="Choose whether to contribute examples."), 400
        if data["enabled"]:
            maker = (
                pg_insert if db.engine.dialect.name == "postgresql" else sqlite_insert
            )
            db.session.execute(
                maker(TrainingConsent)
                .values(user_id=uid, version=CONSENT_VERSION, accepted_at=now())
                .on_conflict_do_nothing(index_elements=["user_id"])
            )
        else:
            TrainingConsent.query.filter_by(user_id=uid).delete()
            GuideExample.query.filter_by(user_id=uid).delete()
            PickOutcome.query.filter_by(user_id=uid).delete()
        db.session.commit()
    return jsonify(enabled=db.session.get(TrainingConsent, uid) is not None)


def clean_text(value):
    value = re.sub(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}", "[email]", value)
    return re.sub(r"https?://[^\s]+", "[link]", value)[:12000]


def collect_reply(receipt, started):
    uid = receipt["user_id"]
    if uid is None:
        return
    # INSERT ... SELECT checks consent at the moment of the write. A new
    # opt-in cannot cover turns that started before the viewer opted in.
    ids = [
        a["id"]
        for a in receipt["response_context"]["suggested_anime"]
        if isinstance(a.get("id"), int)
    ]
    from hashlib import sha256
    from routes.chatbot_tools import build_system_prompt

    values = dict(
        prompt_version=sha256(build_system_prompt("recommend").encode()).hexdigest()[
            :16
        ],
        response_id=receipt["response_id"],
        user_id=uid,
        prompt=clean_text(receipt["prompt"]),
        reply=clean_text(receipt["response"]),
        provider=receipt["provider"],
        model=receipt["model"],
        anime_ids=ids,
        consent_version=CONSENT_VERSION,
        created_at=now(),
    )
    fields = GuideExample.__table__.c
    stmt = select(*(literal(v, type_=fields[k].type) for k, v in values.items())).where(
        TrainingConsent.user_id == uid,
        TrainingConsent.version == CONSENT_VERSION,
        TrainingConsent.accepted_at <= started,
    )
    db.session.execute(insert(GuideExample).from_select(list(values), stmt))
    db.session.commit()


def excluded_titles(uid):
    if not uid:
        return set()
    return {
        i
        for (i,) in db.session.query(TitlePreference.anime_id).filter_by(
            user_id=uid, choice="less"
        )
    }


def avoided_genres(uid):
    from models import Genre, anime_genres

    return {
        name
        for (name,) in db.session.query(Genre.name)
        .join(anime_genres)
        .join(TitlePreference, TitlePreference.anime_id == anime_genres.c.anime_id)
        .filter(TitlePreference.user_id == uid, TitlePreference.choice == "less")
    }


def attribute_watch_status(uid, anime_id, status):
    action = {"plan_to_watch": "save", "watching": "watching", "completed": "seen"}.get(
        status
    )
    if action:
        for (surface,) in db.session.query(PickOutcome.surface).filter_by(
            user_id=uid, anime_id=anime_id, action="shown"
        ):
            record_outcome(uid, anime_id, surface, action)


def record_outcome(uid, anime_id, surface, action):
    # A single observation per viewer, title, surface and action makes retries harmless.
    maker = pg_insert if db.engine.dialect.name == "postgresql" else sqlite_insert
    fields = (
        "user_id",
        "anime_id",
        "surface",
        "action",
        "created_at",
        "consent_version",
    )
    stmt = select(
        literal(uid),
        literal(anime_id),
        literal(surface),
        literal(action),
        literal(now()),
        literal(CONSENT_VERSION),
    ).where(TrainingConsent.user_id == uid, TrainingConsent.version == CONSENT_VERSION)
    db.session.execute(
        maker(PickOutcome).from_select(fields, stmt).on_conflict_do_nothing()
    )


@bp.post("/picks/<int:anime_id>")
@jwt_required()
def choose_pick(anime_id):
    uid = int(get_jwt_identity())
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify(error="Invalid action."), 400
    action, surface = data.get("action"), data.get("surface")
    if action not in (
        "shown",
        "save",
        "seen",
        "less",
        "watching",
        "undo_less",
    ) or surface not in ("guide", "for_you"):
        return jsonify(error="Invalid recommendation action."), 400
    anime = db.get_or_404(Anime, anime_id)
    if action == "less":
        upsert(
            TitlePreference, dict(user_id=uid, anime_id=anime_id), dict(choice="less")
        )
    elif action == "undo_less":
        TitlePreference.query.filter_by(
            user_id=uid, anime_id=anime_id, choice="less"
        ).delete()
        PickOutcome.query.filter_by(
            user_id=uid, anime_id=anime_id, action="less"
        ).delete()
    elif action in ("save", "seen", "watching"):
        status = {"save": "plan_to_watch", "seen": "completed", "watching": "watching"}[
            action
        ]
        maker = pg_insert if db.engine.dialect.name == "postgresql" else sqlite_insert
        attrs = {"status": status}
        if action == "seen" and anime.episodes:
            attrs["episodes_watched"] = anime.episodes
        statement = maker(WatchlistEntry).values(
            user_id=uid, anime_id=anime_id, **attrs
        )
        keys = ["user_id", "anime_id"]
        if action == "save":
            db.session.execute(statement.on_conflict_do_nothing(index_elements=keys))
        else:
            db.session.execute(
                statement.on_conflict_do_update(index_elements=keys, set_=attrs)
            )
    if action != "undo_less":
        record_outcome(uid, anime_id, surface, action)
    db.session.commit()
    return jsonify(ok=True)
