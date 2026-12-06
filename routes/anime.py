from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity, verify_jwt_in_request
from sqlalchemy import func
from sqlalchemy.orm import selectinload
from models import db, Anime, Genre, Rating, FanGenreVote, anime_genres, WatchlistEntry, serialize_catalog_page
from utils.catalog_search import paginate_catalog
from utils.nsfw import HARD_BLOCKED_GENRES, maybe_exclude_nsfw

anime_bp = Blueprint("anime", __name__, url_prefix="/api/anime")


@anime_bp.route("", methods=["GET"])
def list_anime():
    """
    Repeat genre or fan_genre to combine catalog genres and fan tags.
    gmode=all requires every selection. The default is any selection.
    """
    page = max(1, request.args.get("page", 1, type=int))
    per_page = max(1, min(request.args.get("per_page", 20, type=int), 100))
    search = request.args.get("search", "").strip()
    genres = {name.strip() for name in request.args.getlist("genre") if name.strip()}
    fan_genres = {name.strip() for name in request.args.getlist("fan_genre") if name.strip()}
    match_all = request.args.get("gmode") == "all"
    sort_by = request.args.get("sort", "relevance" if search else "api_score")
    order = request.args.get("order", "desc")

    from models import AnimeEdition
    query = Anime.query
    quick = set(request.args.getlist('filter'))
    if 'finished' in quick:
        query = query.filter(Anime.status.in_(['Finished Airing','Finished','Completed']))
    if 'short' in quick:
        query = query.filter(Anime.episodes.between(1,12))
    if 'movie' in quick:
        query = query.filter(Anime.edition.has(format='Movie'))
    if 'starter' in quick:
        query = query.filter(Anime.edition.has(start_here=True))

    # Search by title
    if search:
        query = query.filter(Anime.title_matches(search))

    genre_matches = []
    if genres:
        anime_id = anime_genres.c.anime_id
        matches = db.select(anime_id).join(Genre).where(Genre.name.in_(genres))
        if match_all and len(genres) > 1:
            matches = matches.group_by(anime_id).having(func.count(Genre.id) == len(genres))
        genre_matches.append(Anime.id.in_(matches))
    if fan_genres:
        matches = db.select(FanGenreVote.anime_id).where(FanGenreVote.genre_tag.in_(fan_genres))
        if match_all and len(fan_genres) > 1:
            matches = matches.group_by(FanGenreVote.anime_id).having(
                func.count(db.distinct(FanGenreVote.genre_tag)) == len(fan_genres)
            )
        genre_matches.append(Anime.id.in_(matches))
    if genre_matches:
        query = query.filter(*genre_matches) if match_all else query.filter(db.or_(*genre_matches))

    # Hide NSFW unless the caller opted in via ?include_nsfw=true
    query = maybe_exclude_nsfw(query)

    if sort_by == "community_score":
        scores = (
            db.session.query(Rating.anime_id, func.avg(Rating.score).label("score"))
            .group_by(Rating.anime_id)
            .subquery()
        )
        query = query.outerjoin(scores, scores.c.anime_id == Anime.id)
        sort_column = scores.c.score
    else:
        sort_column = {
            "api_score": Anime.api_score,
            "year": Anime.year,
            "title": func.lower(func.coalesce(func.nullif(Anime.title_english, ""), Anime.title)),
            "episodes": Anime.episodes,
        }.get(sort_by, Anime.api_score)

    relevance = [Anime.title_relevance(search)] if search and sort_by == "relevance" else []
    if 'group' in quick:
        # Group after filtering, before pagination, so page counts stay accurate.
        ranked = query.outerjoin(AnimeEdition).with_entities(Anime.id.label('id'),
            func.row_number().over(partition_by=func.coalesce(AnimeEdition.franchise, -Anime.id),
                order_by=(*relevance, AnimeEdition.start_here.desc(), Anime.year.asc().nullslast(), Anime.id)).label('position')).subquery()
        query = query.filter(Anime.id.in_(db.select(ranked.c.id).where(ranked.c.position == 1)))
    ordering = sort_column.asc() if order == "asc" else sort_column.desc()
    query = query.options(selectinload(Anime.official_genres),selectinload(Anime.edition)).order_by(*relevance, ordering.nullslast(), Anime.id)

    paginated = paginate_catalog(query, page, per_page)

    return jsonify({
        "anime": serialize_catalog_page(paginated.items),
        "total": paginated.total,
        "page": paginated.page,
        "pages": paginated.pages,
        "per_page": per_page,
    }), 200


@anime_bp.route("/<int:anime_id>", methods=["GET"])
def get_anime(anime_id):
    """Full anime detail with community scores and fan genres."""
    anime = db.session.get(Anime, anime_id)
    if not anime:
        return jsonify({"error": "Anime not found."}), 404

    data = anime.to_dict(include_community=True)

    # If user is logged in, include their personal rating & genre votes
    try:
        verify_jwt_in_request(optional=True)
        uid = get_jwt_identity()
        if uid:
            uid = int(uid)
            rating = db.session.query(Rating).filter_by(user_id=uid, anime_id=anime_id).first()
            data["user_rating"] = rating.to_dict() if rating else None

            votes = db.session.query(FanGenreVote).filter_by(user_id=uid, anime_id=anime_id).all()
            data["user_genre_votes"] = [v.genre_tag for v in votes]

            wl = db.session.query(WatchlistEntry).filter_by(user_id=uid, anime_id=anime_id).first()
            data["user_watch_status"] = wl.to_dict() if wl else None
    except Exception:
        data["user_rating"] = None
        data["user_genre_votes"] = []
        data["user_watch_status"] = None

    return jsonify({"anime": data}), 200


@anime_bp.route("/<int:anime_id>/related", methods=["GET"])
def get_related(anime_id):
    """Same-franchise entries (seasons/movies/specials) in release order.

    Relations aren't stored locally, so they're fetched live from AniList and
    mapped back to our catalog by anilist_id. On any AniList failure we return
    an empty list (200) so the detail page is never broken by an upstream error.
    """
    anime = db.session.get(Anime, anime_id)
    if not anime:
        return jsonify({"error": "Anime not found."}), 404
    if not anime.anilist_id:
        return jsonify({"related": []}), 200

    from utils.anilist import AniListClient, assemble_franchise

    try:
        client = AniListClient()
        nodes = assemble_franchise(anime.anilist_id, client.get_anime_relations)
    except Exception:
        return jsonify({"related": []}), 200

    # Map AniList ids -> local catalog rows in one query.
    local = {
        a.anilist_id: a
        for a in Anime.query.filter(Anime.anilist_id.in_(list(nodes.keys()))).all()
    }

    items = []
    for aid, node in nodes.items():
        a = local.get(aid)
        # Hard-block NSFW policy applies to the strip like everywhere else:
        # AniList's isAdult flag for remote-only nodes, local genre tags
        # for catalog entries.
        if node.get("is_adult"):
            continue
        if a and any(g.name in HARD_BLOCKED_GENRES for g in a.official_genres):
            continue
        year, month, day = node.get("year"), node.get("month"), node.get("day")
        sort_key = (
            year if year is not None else 9999,
            month if month is not None else 99,
            day if day is not None else 99,
            (node.get("title") or "").lower(),
        )
        items.append((sort_key, {
            "anilist_id": aid,
            "id": a.id if a else None,
            "title": (a.title_english or a.title) if a else node.get("title"),
            "format": node.get("format"),
            "release_date": node.get("release_date"),
            "year": year,
            "image_url": (a.image_url if (a and a.image_url) else node.get("image_url")),
            "is_current": aid == anime.anilist_id,
        }))

    items.sort(key=lambda x: x[0])
    return jsonify({"related": [payload for _, payload in items]}), 200


@anime_bp.route("/<int:anime_id>/similar", methods=["GET"])
def get_similar(anime_id):
    """Catalog anime most similar to this one (tag/genre/format/era DNA),
    personalized when a JWT is present. Franchise entries are returned
    separately — they are siblings, not 'similar' picks."""
    from utils.similarity import similar_to

    a = db.session.get(Anime, anime_id)
    if not a:
        return jsonify({"error": "Anime not found"}), 404

    try:
        limit = int(request.args.get("limit", 12))
    except ValueError:
        limit = 12
    limit = min(max(limit, 1), 24)
    include_nsfw = request.args.get("include_nsfw", "").lower() == "true"

    user_id = None
    try:
        verify_jwt_in_request(optional=True)
        uid = get_jwt_identity()
        if uid:
            user_id = int(uid)
    except Exception:
        user_id = None

    out = similar_to(a, limit=limit, user_id=user_id, include_nsfw=include_nsfw)
    return jsonify({"seed": a.to_dict(), **out})


@anime_bp.route("/<int:anime_id>/ratings", methods=["GET"])
def get_anime_ratings(anime_id):
    """All ratings for an anime, with pagination."""
    anime = db.session.get(Anime, anime_id)
    if not anime:
        return jsonify({"error": "Anime not found."}), 404

    page = request.args.get("page", 1, type=int)
    per_page = min(request.args.get("per_page", 20, type=int), 100)

    paginated = (
        Rating.query
        .filter_by(anime_id=anime_id)
        .order_by(Rating.updated_at.desc())
        .paginate(page=page, per_page=per_page, error_out=False)
    )

    ratings = []
    for r in paginated.items:
        rd = r.to_dict()
        rd["username"] = r.user.username
        ratings.append(rd)

    return jsonify({
        "ratings": ratings,
        "total": paginated.total,
        "page": paginated.page,
        "pages": paginated.pages,
        "community_score": anime.get_community_score(),
        "rating_count": anime.get_rating_count(),
    }), 200


@anime_bp.route("/genres", methods=["GET"])
def list_genres():
    """All available genres, grouped by category."""
    query = db.session.query(Genre)
    catalog_only = request.args.get("catalog", "").lower() == "true"
    if catalog_only:
        visible = maybe_exclude_nsfw(db.session.query(Anime.id))
        query = query.join(anime_genres).filter(anime_genres.c.anime_id.in_(visible)).distinct()
        fan_tags = db.session.scalars(
            db.select(FanGenreVote.genre_tag)
            .where(FanGenreVote.anime_id.in_(visible))
            .distinct().order_by(FanGenreVote.genre_tag)
        ).all()
    genres = query.order_by(Genre.category, Genre.name).all()
    grouped = {}
    for g in genres:
        grouped.setdefault(g.category, []).append(g.to_dict())
    payload = {"genres": grouped, "all": [g.to_dict() for g in genres]}
    if catalog_only:
        payload["fan_tags"] = fan_tags
    return jsonify(payload), 200


@anime_bp.route("/top", methods=["GET"])
def top_anime():
    """Top-rated anime by community score."""
    limit = max(1, min(request.args.get("limit", 10, type=int) or 10, 50))

    subq = (
        db.session.query(
            Rating.anime_id,
            func.avg(Rating.score).label("avg_score"),
            func.count(Rating.id).label("num_ratings"),
        )
        .group_by(Rating.anime_id)
        .having(func.count(Rating.id) >= 1)
        .subquery()
    )

    results_query = (
        db.session.query(Anime, subq.c.avg_score, subq.c.num_ratings)
        .join(subq, Anime.id == subq.c.anime_id)
    )
    results_query = maybe_exclude_nsfw(results_query)

    results = (
        results_query
        .order_by(subq.c.avg_score.desc())
        .limit(limit)
        .all()
    )

    top = []
    for anime, avg_score, num_ratings in results:
        d = anime.to_dict(include_community=False)
        d["community_score"] = round(float(avg_score), 1)
        d["rating_count"] = num_ratings
        top.append(d)

    return jsonify({"top_anime": top}), 200
