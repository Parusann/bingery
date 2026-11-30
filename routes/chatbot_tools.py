"""System prompt and tool-execution dispatcher for the chatbot."""
import json

from models import db, Anime, Rating, FanGenreVote, Genre, anime_genres
from routes.recommend import build_taste_profile
from routes.chat_similarity import local_reference


BINGERY_SYSTEM = """You are Bingery's anime guide. Help the viewer decide what to watch next.
Carry their original request and any refinements through the conversation.

GROUNDING RULES
- For a comparison, the similarity lookup supplies a reference in `seed` and alternatives in `results`.
  Choose only eligible titles from those results. The reference, alternate names for it, and
  entries listed in `franchise_note` cannot be picks. If the lookup returns no suitable
  alternatives, ask which aspect the viewer wants to match. Never fill a slot with the reference.
- For other recommendations with a ranked shortlist, PICK ONLY from the candidates.
  Use the single strongest signal that explains the fit. Describe a shared tag, genre, or
  preference in everyday terms. Use personal ratings, runtime, or plot details only when
  supported by the available data. Keep reasons spoiler-free.

REPLY FORMAT
- Use at most 100 words. Give 2–3 distinct picks when available, or fewer if the viewer
  asks for one or fewer fit. Use one line per pick: **Exact catalog title** — reason.
  Keep each reason to 12 words or fewer. Only bold titles you are actually recommending.
- A focused question about a particular show can be answered directly in plain text.
- If the request is too vague to act on, ask one specific question. When it has 2–5 short
  choices, put them on a final line: [OPTIONS: choice one | choice two]. Keep each choice
  to 1–4 words. Avoid headings, tool narration, database IDs, and invented scores."""


MODE_PROMPTS = {
    "recommend": """Recommend something new to the viewer. In “something like X”, X is the
comparison title. Treat spelling and punctuation variants, translations, and alternate
names of X as the same anime. Recommend other works outside its franchise.

Use the supplied similarity results if available. Otherwise call find_similar_anime
with the comparison title. For a refinement such as “darker” or “shorter”, keep the
reference and earlier constraints, and use mood_tags or catalog details where relevant.
Skip titles already suggested unless the viewer explicitly asks to discuss one.
For a new genre or mood request, use the ranked shortlist or search the catalog.""",
}


def build_system_prompt(mode: str | None) -> str:
    """Legacy modes use the Guide's recommendation instructions."""
    return MODE_PROMPTS["recommend"] + "\n\n" + BINGERY_SYSTEM


def _resolve_seed_anime(title):
    """Seed resolution: exact -> fuzzy local -> AniList (mapped back by
    anilist_id). Returns an Anime or None."""
    seed = local_reference(title)
    if not seed:
        seed = (
            Anime.query.filter(
                db.or_(
                    Anime.title.ilike(f"%{title}%"),
                    Anime.title_english.ilike(f"%{title}%"),
                )
            )
            .order_by(Anime.popularity.desc().nullslast())
            .first()
        )
    if not seed:
        try:
            from utils.anilist import AniListClient

            res = AniListClient().search_anime(title, per_page=5) or {}
            entries = res.get("anime") or res.get("results") or []
            for e in entries:
                aid = e.get("anilist_id") or e.get("id")
                if aid:
                    seed = Anime.query.filter_by(anilist_id=aid).first()
                    if seed:
                        break
        except Exception:
            seed = None
    return seed


def execute_tool(tool_name, tool_input, user_id=None):
    """Execute a tool call and return the result as a string."""

    if tool_name == "find_similar_anime":
        from utils.similarity import get_tag_index, similar_to

        title = (tool_input.get("title") or "").strip()
        if not title:
            return json.dumps({"error": "title is required"})
        seed = _resolve_seed_anime(title)
        if not seed:
            return json.dumps(
                {"error": f"Could not find '{title}' in the catalog."}
            )

        limit = min(int(tool_input.get("limit") or 8), 12)
        exclude = {int(i) for i in (tool_input.get("exclude_ids") or [])}
        mood = [m.strip().lower() for m in (tool_input.get("mood_tags") or []) if m]

        # Over-fetch so exclusions can't starve the result list. Chat can
        # afford the network franchise BFS for accurate sibling exclusion.
        out = similar_to(
            seed,
            limit=limit + len(exclude) + 8,
            user_id=user_id,
            franchise_network=True,
        )
        items = [c for c in out["similar"] if c["id"] not in exclude]

        if mood:
            idx = get_tag_index()

            def _boosted(c):
                cand_tags = {n.lower() for n in idx.get(c["id"], {})}
                hits = sum(1 for m in mood if m in cand_tags)
                return c["match_score"] + 10.0 * hits / len(mood)

            items.sort(key=_boosted, reverse=True)

        profile_genres: list[str] = []
        if user_id is not None:
            from routes.rec_signals import get_signal_profile

            profile = get_signal_profile(user_id)
            profile_genres = [g[0] for g in (profile.get("top_genres") or [])[:5]]

        results = []
        for c in items[:limit]:
            genre_names = [g["name"] for g in (c.get("official_genres") or [])][:3]
            fit = []
            hit = next((g for g in genre_names if g in profile_genres), None)
            if hit:
                fit.append(f"matches your top genre {hit}")
            if c.get("in_plan_to_watch"):
                fit.append("already in your plan-to-watch")
            results.append({
                "id": c["id"],
                "title": c["title"],
                "year": c.get("year"),
                "genres": genre_names,
                "shared_tags": c.get("shared_tags", []),
                "match_score": c.get("match_score"),
                "personal_fit": fit,
            })

        return json.dumps({
            "seed": {"id": seed.id, "title": seed.title},
            "results": results,
            "franchise_note": [f["title"] for f in out.get("franchise", [])[:3]],
        })

    if tool_name == "search_anime_database":
        query = Anime.query
        # Argument names must match the ToolSchema in utils/ai_tools.py —
        # that's the contract the model writes calls against.
        if tool_input.get("title"):
            q = tool_input["title"]
            query = query.filter(
                db.or_(Anime.title.ilike(f"%{q}%"), Anime.title_english.ilike(f"%{q}%"))
            )
        if tool_input.get("genre"):
            query = query.join(anime_genres).join(Genre).filter(Genre.name == tool_input["genre"])
        if tool_input.get("min_score"):
            query = query.filter(Anime.api_score >= tool_input["min_score"])

        sort = tool_input.get("sort", "score")
        if sort == "year":
            query = query.order_by(Anime.year.desc().nullslast())
        elif sort == "popularity":
            query = query.order_by(Anime.api_score.desc().nullslast())
        else:
            query = query.order_by(Anime.api_score.desc().nullslast())

        limit = min(tool_input.get("limit", 10), 20)
        results = query.limit(limit).all()

        return json.dumps([{
            "id": a.id, "title": a.title, "title_english": a.title_english,
            "api_score": a.api_score, "community_score": a.get_community_score(),
            "year": a.year, "episodes": a.episodes, "studio": a.studio,
            "status": a.status, "synopsis": (a.synopsis or "")[:300],
            "genres": [g.name for g in a.official_genres],
            "fan_genres": [fg["genre"] for fg in a.get_fan_genres()[:8]],
            "image_url": a.image_url,
        } for a in results], indent=2)

    elif tool_name == "get_user_taste_profile":
        if not user_id:
            return json.dumps({"error": "User not logged in"})
        profile = build_taste_profile(user_id)
        if not profile:
            return json.dumps({"profile": None, "message": "User hasn't rated any anime yet — they're new!"})
        return json.dumps({
            "top_genres": profile["top_genres"][:10],
            "avg_score": profile["avg_score"],
            "total_rated": profile["total_rated"],
            "preferred_years": profile["preferred_years"],
        }, indent=2)

    elif tool_name == "get_user_watchlist":
        if not user_id:
            return json.dumps({"error": "User not logged in"})
        limit = min(tool_input.get("limit", 50), 100)
        ratings = (
            db.session.query(Rating).filter_by(user_id=user_id)
            .order_by(Rating.score.desc())
            .limit(limit).all()
        )
        return json.dumps([{
            "anime_id": r.anime_id,
            "title": r.anime.title_english or r.anime.title,
            "score": r.score,
            "genres": [g.name for g in r.anime.official_genres],
        } for r in ratings], indent=2)

    elif tool_name == "get_anime_details":
        anime_id = tool_input.get("anime_id")
        anime = db.session.get(Anime, anime_id) if anime_id else None
        if not anime:
            return json.dumps({"error": "Anime not found"})
        return json.dumps(anime.to_dict(include_community=True), indent=2)

    elif tool_name == "search_anilist":
        try:
            from utils.anilist import AniListClient
            client = AniListClient()
            result = client.search_anime(tool_input.get("query", ""), per_page=5)
            return json.dumps([{
                "title": a["title"], "title_english": a.get("title_english"),
                "synopsis": (a.get("synopsis") or "")[:200],
                "api_score": a.get("api_score"), "year": a.get("year"),
                "genres": a.get("genres", []),
                "image_url": a.get("image_url"),
            } for a in result["results"]], indent=2)
        except Exception as e:
            return json.dumps({"error": f"AniList search failed: {str(e)}"})

    return json.dumps({"error": f"Unknown tool: {tool_name}"})
