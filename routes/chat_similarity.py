"""Resolve comparison titles and keep the Guide's visible picks tied to its lookup."""
import re
import unicodedata

from models import Anime, AnimeTitleAlias, db
from utils.nsfw import HARD_BLOCKED_GENRES, SOFT_BLOCKED_GENRES


def title_key(text):
    return "".join(ch for ch in unicodedata.normalize("NFKC", text or "").casefold() if ch.isalnum())


def local_reference(text, *, allow_trailing_words=False):
    """Match a whole catalog alias, tolerating punctuation and trailing request details."""
    text = text.strip(" \t\n\"“”'!?")
    if not text:
        return None
    aliases = (Anime.title, Anime.title_english, Anime.title_japanese)
    exact = Anime.query.filter(db.or_(*(db.func.lower(a) == text.lower() for a in aliases))).order_by(
        Anime.popularity.desc().nullslast(), Anime.id
    ).first()
    if exact:
        return exact

    keys = {title_key(text)}
    spellings = [text]
    if allow_trailing_words:
        # Allow "title but shorter" without silently turning an unknown title
        # into a different, shorter one that happens to share its first word.
        for suffix in re.finditer(r"[,!?]|\s+(?:but|with|without|please|preferably|except|that|and)\b", text[:360], re.I):
            keys.add(title_key(text[:suffix.start()]))
            spellings.append(text[:suffix.start()].strip())
    for spelling in sorted(set(spellings), key=len, reverse=True):
        alias_match = (Anime.query.join(AnimeTitleAlias)
                       .filter(db.func.lower(AnimeTitleAlias.title) == spelling.lower())
                       .order_by(Anime.popularity.desc().nullslast(), Anime.id).first())
        if alias_match:
            return alias_match
    keys.discard("")
    best_id, best_length = None, 0
    rows = db.session.query(Anime.id, *aliases).order_by(Anime.popularity.desc().nullslast(), Anime.id)
    for anime_id, *names in rows.yield_per(500):
        for name in names:
            key = title_key(name)
            if len(key) > best_length and key in keys:
                best_id, best_length = anime_id, len(key)
    return db.session.get(Anime, best_id) if best_id is not None else None


_COMPARISON = re.compile(
    r"(?:\b(?:similar to|(?:something|anything|more|anime|shows?|series|movies?) like"
    r"|if (?:i|we) (?:really )?(?:liked|loved|enjoyed)|(?:darker|lighter|shorter|longer) than)"
    r"|^like)\s+(.+)", re.IGNORECASE,
)
_MORE = re.compile(r"^(?:something (?:else|darker|lighter|shorter)|more like (?:that|this)|another one|any others)\b", re.I)
_DETAIL_QUESTION = re.compile(
    r"^(?:(?:is|was|does)\s+(?!there\b|anything\b|anyone\b)|tell me (?:more )?about\b"
    r"|what (?:is|was) .+ about\b|how many episodes\b)", re.I,
)


def asks_about_title(message):
    return bool(_DETAIL_QUESTION.match(message.strip()))


def comparison_reference(message, history):
    if asks_about_title(message):
        return None
    match = _COMPARISON.search(message)
    if _MORE.search(message.strip()) and (not match or title_key(match[1]) in {"that", "this"}):
        match = None
        for turn in reversed(history):
            if turn.get("role") == "user":
                previous = turn.get("content", "")
                if _MORE.search(previous) and re.search(r"\blike (?:that|this)\b", previous, re.I):
                    continue
                match = _COMPARISON.search(previous)
                if match or not _MORE.search(previous):
                    break
    return local_reference(match[1], allow_trailing_words=True) if match else None


def anime_card(anime):
    return {
        "id": anime.id, "title": anime.title_english or anime.title,
        "image_url": anime.image_url, "year": anime.year,
        "genres": [genre.name for genre in anime.official_genres[:3]],
    }


def visible_anime(anime):
    return anime is not None and not any(
        genre.name in HARD_BLOCKED_GENRES or genre.name in SOFT_BLOCKED_GENRES
        for genre in anime.official_genres
    )


def _catalog_reason(result):
    tags = result.get("shared_tags") or []
    if tags:
        return "Shares " + " and ".join(tags[:2]) + "."
    genres = result.get("genres") or []
    if genres:
        return "A " + " / ".join(genres[:2]) + " pick from the similarity search."
    return "A match from the catalog’s similarity search."


def grounded_picks(lookup, seed, text, excluded, *, limit=3):
    """Render only complete recommendation lines for eligible results, or use ranked evidence."""
    names = {title_key(n) for n in (seed.title, seed.title_english, seed.title_japanese) if n}
    choices = {}
    by_name = {}
    for result in lookup.get("results", []):
        anime = db.session.get(Anime, result["id"])
        if not visible_anime(anime) or anime.id in excluded or anime.id == seed.id:
            continue
        aliases = {title_key(n) for n in (anime.title, anime.title_english, anime.title_japanese) if n}
        if aliases & names:
            continue
        choices[anime.id] = (anime_card(anime), result)
        by_name.update((name, anime.id) for name in aliases)

    selected = {}
    for line in text.splitlines():
        item = re.fullmatch(r"\s*(?:[-*•]\s+|\d+[.)]\s+)?\*\*(.+?)\*\*\s*[—–:\-]\s*(.+?)\s*", line)
        if not item or "**" in item[2]:
            continue
        anime_id = by_name.get(title_key(item[1]))
        if anime_id in choices:
            reason = item[2]
            if any(name in title_key(reason) for name in names):
                reason = _catalog_reason(choices[anime_id][1])
            selected.setdefault(anime_id, reason)
    closing_question = ""
    last_line = text.rstrip().splitlines()[-1].strip() if text.strip() else ""
    if selected and last_line.endswith("?") and "*" not in last_line and not any(
        name in title_key(last_line) for name in names
    ):
        closing_question = last_line
    if not selected:
        # A genuine clarifying question can still be useful when the viewer
        # added constraints that none of the ranked titles clearly meet.
        is_clarifier = re.match(r"^(?:(?:what|which) (?:aspect|part)|do you prefer)\b", last_line, re.I)
        if is_clarifier and text.strip() == last_line and last_line.endswith("?"):
            return [], last_line.replace("**", "")
        for anime_id, (_, result) in choices.items():
            selected[anime_id] = _catalog_reason(result)
            if len(selected) == limit:
                break

    refs, lines = [], []
    for anime_id, reason in list(selected.items())[:limit]:
        card, _ = choices[anime_id]
        refs.append({**card, 'reason': reason})
        lines.append(f"**{card['title']}** — {reason}")
    if closing_question:
        lines.append(closing_question)
    return refs, "\n".join(lines) or "Which part of the original would you most like another show to share?"
