from flask import Blueprint, request, jsonify
from sqlalchemy.orm import selectinload
from models import db, Anime, AnimeTitleAlias, Genre, anime_genres, serialize_catalog_page
from utils.nsfw import maybe_exclude_nsfw

search_bp = Blueprint("search", __name__, url_prefix="/api/search")


@search_bp.route("/autocomplete", methods=["GET"])
def autocomplete():
    """
    GET /api/search/autocomplete?q=ste&limit=8
    Fast, lightweight autocomplete for the search bar.
    Returns minimal data: id, title, image, year, score.
    """
    q = request.args.get("q", "").strip()
    if len(q) < 2:
        return jsonify({"results": []}), 200

    limit = max(1, min(request.args.get("limit", 8, type=int) or 8, 20))

    results = (
        maybe_exclude_nsfw(Anime.query)
        .options(selectinload(Anime.official_genres),selectinload(Anime.edition))
        .filter(Anime.title_matches(q))
        .order_by(
            db.case(
                (db.or_(db.func.lower(Anime.title_english) == q.lower(),
                        db.func.lower(Anime.title) == q.lower(),
                        db.func.lower(Anime.title_japanese) == q.lower()), 0),
                (Anime.id.in_(db.select(AnimeTitleAlias.anime_id).where(
                    db.func.lower(AnimeTitleAlias.title) == q.lower())), 1),
                (Anime.title_english.istartswith(q, autoescape=True), 2),
                (Anime.title.istartswith(q, autoescape=True), 3),
                else_=4,
            ),
            Anime.api_score.desc().nullslast(),
            Anime.id,
        )
        .limit(limit)
        .all()
    )

    return jsonify({
        "results": [{
            "id": a.id,
            "title": a.title,
            "title_english": a.title_english,
            "image_url": a.image_url,
            "year": a.year,
            "api_score": a.api_score,
            "episodes": a.episodes,
            "genres": [g.name for g in a.official_genres[:3]],
        } for a in results]
    }), 200


@search_bp.route("/full", methods=["GET"])
def full_search():
    """
    GET /api/search/full?q=mystery&genres=Horror,Thriller&year_min=2015&min_score=7&sort=score&page=1
    Advanced search with multiple filters.
    """
    q = request.args.get("q", "").strip()
    genres_param = request.args.get("genres", "").strip()
    year_min = request.args.get("year_min", type=int)
    year_max = request.args.get("year_max", type=int)
    min_score = request.args.get("min_score", type=float)
    status = request.args.get("status", "").strip()
    sort = request.args.get("sort", "score")
    page = max(1, request.args.get("page", 1, type=int) or 1)
    per_page = max(1, min(request.args.get("per_page", 24, type=int) or 24, 100))

    query = maybe_exclude_nsfw(Anime.query)

    if q:
        query = query.filter(db.or_(
            Anime.title_matches(q),
            Anime.synopsis.icontains(q, autoescape=True),
        ))

    if genres_param:
        genre_names = [g.strip() for g in genres_param.split(",") if g.strip()]
        if genre_names:
            query = query.join(anime_genres).join(Genre).filter(Genre.name.in_(genre_names))

    if year_min:
        query = query.filter(Anime.year >= year_min)
    if year_max:
        query = query.filter(Anime.year <= year_max)
    if min_score:
        query = query.filter(Anime.api_score >= min_score)
    if status:
        query = query.filter(Anime.status == status)

    # Sorting
    if sort == "year":
        query = query.order_by(Anime.year.desc().nullslast())
    elif sort == "title":
        query = query.order_by(Anime.title.asc())
    elif sort == "newest":
        query = query.order_by(Anime.year.desc().nullslast(), Anime.api_score.desc().nullslast())
    else:
        query = query.order_by(Anime.api_score.desc().nullslast())

    query = query.options(selectinload(Anime.official_genres)).order_by(Anime.id)
    paginated = query.distinct().paginate(page=page, per_page=per_page, error_out=False)

    return jsonify({
        "results": serialize_catalog_page(paginated.items),
        "total": paginated.total,
        "page": paginated.page,
        "pages": paginated.pages,
    }), 200
