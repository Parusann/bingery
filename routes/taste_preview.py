"""Three-title taste preview shared by visitors and new accounts."""

from flask import jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy import func

from models import (
    db,
    Anime,
    AnimeEdition,
    TitlePreference,
    WatchlistEntry,
    anime_genres,
)
from routes.contributions import bp, excluded_titles, avoided_genres
from utils.similarity import title_root
from utils.nsfw import maybe_exclude_nsfw


def preview(ids, uid=None, limit=3):
    seeds = maybe_exclude_nsfw(Anime.query.filter(Anime.id.in_(ids))).all()
    if len(seeds) != 3:
        return []
    by_genre = {s.id: {g.name for g in s.official_genres} for s in seeds}
    genres = {g.id for s in seeds for g in s.official_genres}
    blocked = set(ids) | excluded_titles(uid)
    if uid:
        blocked.update(
            i
            for (i,) in db.session.query(WatchlistEntry.anime_id).filter_by(user_id=uid)
        )
    roots = {s.edition.franchise for s in seeds if s.edition}
    names = {title_root(v) for s in seeds for v in (s.title, s.title_english) if v}
    avoid = avoided_genres(uid) if uid else set()
    overlap = (
        db.select(anime_genres.c.anime_id, func.count().label("hits"))
        .where(anime_genres.c.genre_id.in_(genres))
        .group_by(anime_genres.c.anime_id)
        .subquery()
    )
    candidates = (
        maybe_exclude_nsfw(Anime.query.join(overlap, overlap.c.anime_id == Anime.id))
        .filter(~Anime.id.in_(blocked), Anime.status != "Upcoming")
        .outerjoin(AnimeEdition)
        .filter(
            db.or_(AnimeEdition.anime_id.is_(None), AnimeEdition.start_here.is_(True))
        )
        .order_by(
            AnimeEdition.start_here.desc().nullslast(),
            overlap.c.hits.desc(),
            Anime.api_score.desc().nullslast(),
            Anime.id,
        )
        .limit(100)
    )
    result = []
    ranked = candidates.all()
    if avoid:
        ranked.sort(
            key=lambda a: (
                a.edition is None,
                -len(genres & {g.id for g in a.official_genres})
                + len(avoid & {g.name for g in a.official_genres}),
            )
        )
    for candidate in ranked:
        candidate_names = {
            title_root(v) for v in (candidate.title, candidate.title_english) if v
        }
        if names & candidate_names:
            continue
        if candidate.edition and candidate.edition.franchise in roots:
            continue
        if candidate.edition:
            roots.add(candidate.edition.franchise)
        names.update(candidate_names)
        tags = {g.name for g in candidate.official_genres}
        seed = max(seeds, key=lambda a: len(tags & by_genre[a.id]))
        why = ", ".join(sorted(tags & by_genre[seed.id])[:2])
        result.append(
            dict(
                anime=candidate.to_dict(False),
                reason=f"Shares {why} with {seed.title_english or seed.title}.",
                relevance_score=None,
            )
        )
        if len(result) == limit:
            break
    return result


@bp.route("/preview", methods=["GET", "PUT"])
@jwt_required(optional=True)
def taste_preview():
    uid = get_jwt_identity()
    if request.method == "PUT" and not uid:
        return jsonify(error="Sign in to save your picks."), 401
    try:
        ids = list(dict.fromkeys(map(int, request.args.getlist("seed"))))
    except ValueError:
        ids = []
    if len(ids) != 3:
        return jsonify(error="Choose three different anime."), 400
    picks = preview(ids, int(uid) if uid else None)
    if request.method == "PUT":
        if maybe_exclude_nsfw(Anime.query.filter(Anime.id.in_(ids))).count() != 3:
            return jsonify(error="One of your picks is unavailable."), 400
        from routes.contributions import upsert

        TitlePreference.query.filter_by(user_id=int(uid), choice="seed").delete()
        for aid in ids:
            upsert(
                TitlePreference,
                dict(user_id=int(uid), anime_id=aid),
                dict(choice="seed"),
            )
        db.session.commit()
    return jsonify(recommendations=picks)
