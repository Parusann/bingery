from datetime import datetime, timezone
from flask import current_app
from flask_sqlalchemy import SQLAlchemy

from utils.catalog_search import catalog_title_key, title_key

db = SQLAlchemy()

# ─── Association table: official genres ↔ anime ─────────────────────────────

anime_genres = db.Table(
    "anime_genres",
    db.Column("anime_id", db.Integer, db.ForeignKey("anime.id"), primary_key=True),
    db.Column("genre_id", db.Integer, db.ForeignKey("genre.id"), primary_key=True),
)


# ─── Genre (official, from API sources like MAL / AniList) ──────────────────

class Genre(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(60), unique=True, nullable=False)
    # 'standard' = MAL/AniList genre, 'demographic' = shounen/seinen/etc,
    # 'theme' = isekai/mecha/etc, 'setting' = school/space/etc
    category = db.Column(db.String(30), nullable=False, default="standard")

    def to_dict(self):
        return {"id": self.id, "name": self.name, "category": self.category}


# ─── Tag (AniList content tags: Isekai, Time Loop, Tragedy, ...) ─────────────

class Tag(db.Model):
    __tablename__ = "tags"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False, index=True)
    category = db.Column(db.String(60), nullable=False, default="")

    def to_dict(self):
        return {"id": self.id, "name": self.name, "category": self.category}


class AnimeTag(db.Model):
    """Association object: tag relevance rank (0-100) rides on the link."""
    __tablename__ = "anime_tags"
    anime_id = db.Column(db.Integer, db.ForeignKey("anime.id"), primary_key=True)
    tag_id = db.Column(db.Integer, db.ForeignKey("tags.id"), primary_key=True)
    rank = db.Column(db.Integer, nullable=False)

    tag = db.relationship("Tag")
    anime = db.relationship(
        "Anime", backref=db.backref("tag_links", cascade="all, delete-orphan")
    )


# ─── User ────────────────────────────────────────────────────────────────────

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(128), nullable=False)
    avatar_url = db.Column(db.String(300), default=None)
    bio = db.Column(db.String(500), default="")
    display_name = db.Column(db.String(80), nullable=True, default=None)
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    taste_profile_cache = db.Column(db.Text, nullable=True)

    # Relationships
    ratings = db.relationship("Rating", backref="user", lazy="dynamic")
    fan_genre_votes = db.relationship("FanGenreVote", backref="user", lazy="dynamic")

    def to_dict(self, include_stats=False):
        data = {
            "id": self.id,
            "username": self.username,
            "email": self.email,
            "avatar_url": self.avatar_url,
            "bio": self.bio,
            "display_name": self.display_name,
            "created_at": self.created_at.isoformat(),
            # Solo-owner app: "admin" is exactly the OWNER_EMAIL account.
            "is_owner": self.email == current_app.config.get("OWNER_EMAIL"),
        }
        if include_stats:
            data["total_ratings"] = self.ratings.count()
            data["total_genre_votes"] = self.fan_genre_votes.count()
            data["average_score"] = (
                db.session.query(db.func.avg(Rating.score))
                .filter(Rating.user_id == self.id)
                .scalar()
            )
            if data["average_score"]:
                data["average_score"] = round(float(data["average_score"]), 1)
        return data


class ScheduleEvidence(db.Model):
    anime_id = db.Column(db.Integer, db.ForeignKey("anime.id"), primary_key=True)
    episode_number = db.Column(db.Integer, primary_key=True)
    track = db.Column(db.String(3), primary_key=True)
    air_at = db.Column(db.DateTime, nullable=False)
    source = db.Column(db.String(40), nullable=False)
    url = db.Column(db.Text, nullable=False)


class DubProjectionHold(db.Model):
    anime_id = db.Column(db.Integer, db.ForeignKey("anime.id"), primary_key=True)
    first_episode = db.Column(db.Integer, primary_key=True)
    last_episode = db.Column(db.Integer)
    source_url = db.Column(db.Text, nullable=False)


class EpisodeAnnouncement(db.Model):
    anime_id = db.Column(db.Integer, db.ForeignKey("anime.id"), primary_key=True)
    episode_number = db.Column(db.Integer, primary_key=True)
    release_date = db.Column(db.String(10), nullable=False)
    source_url = db.Column(db.Text, nullable=False)


class SeasonAnnouncement(db.Model):
    anime_id = db.Column(db.Integer, db.ForeignKey("anime.id"), primary_key=True)
    year = db.Column(db.Integer, nullable=False)
    season = db.Column(db.String(8), nullable=False)
    release_date = db.Column(db.String(10))
    source_url = db.Column(db.Text, nullable=False)


class CalendarSubscription(db.Model):
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), primary_key=True)
    token = db.Column(db.String(64), unique=True, nullable=False)


class TrainingConsent(db.Model):
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), primary_key=True)
    version = db.Column(db.String(48), nullable=False)
    accepted_at = db.Column(db.DateTime, nullable=False)


class GuideExample(db.Model):
    response_id = db.Column(db.String(32), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("training_consent.user_id", ondelete="CASCADE"), nullable=False, index=True)
    prompt = db.Column(db.Text, nullable=False)
    reply = db.Column(db.Text, nullable=False)
    provider = db.Column(db.String(32), nullable=False)
    model = db.Column(db.Text)
    anime_ids = db.Column(db.JSON, nullable=False)
    prompt_version = db.Column(db.String(16), nullable=False)
    consent_version = db.Column(db.String(48), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False)


class GuidePickOutcome(db.Model):
    response_id = db.Column(db.String(32), db.ForeignKey("guide_example.response_id", ondelete="CASCADE"), primary_key=True)
    anime_id = db.Column(db.Integer, db.ForeignKey("anime.id"), primary_key=True)
    action = db.Column(db.String(16), primary_key=True)
    created_at = db.Column(db.DateTime, nullable=False)


class PickOutcome(db.Model):
    user_id = db.Column(db.Integer, db.ForeignKey("training_consent.user_id", ondelete="CASCADE"), primary_key=True)
    anime_id = db.Column(db.Integer, db.ForeignKey("anime.id"), primary_key=True)
    surface = db.Column(db.String(16), primary_key=True)
    action = db.Column(db.String(16), primary_key=True)
    created_at = db.Column(db.DateTime, nullable=False)
    consent_version = db.Column(db.String(48), nullable=False)


class TitlePreference(db.Model):
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), primary_key=True)
    anime_id = db.Column(db.Integer, db.ForeignKey("anime.id"), primary_key=True)
    choice = db.Column(db.String(16), nullable=False)


class ChatFeedback(db.Model):
    """The prompt and the Guide reply a viewer chose to rate."""

    __tablename__ = "chat_feedback"
    __table_args__ = (
        db.CheckConstraint("rating IN ('like', 'dislike')", name="ck_chat_feedback_rating"),
    )

    response_id = db.Column(db.String(32), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    provider = db.Column(db.String(32), nullable=False)
    model = db.Column(db.Text, nullable=True)
    prompt = db.Column(db.Text, nullable=False)
    response = db.Column(db.Text, nullable=False)
    response_context = db.Column(db.JSON, nullable=False)
    rating = db.Column(db.String(7), nullable=False)
    reasons = db.Column(db.JSON, nullable=False)
    comment = db.Column(db.String(2000), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False)
    updated_at = db.Column(db.DateTime, nullable=False)


# ─── PendingSignup (awaiting email verification) ───────────────────────────

class PendingSignup(db.Model):
    """A sign-up awaiting email verification. Becomes a User when the
    6-digit code is verified; never serialized to clients.

    All datetimes are naive UTC (SQLite returns naive values), set
    explicitly by routes/auth.py rather than via column defaults so the
    route's monkeypatchable clock is the single time source.
    """

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    username = db.Column(db.String(80), nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)
    display_name = db.Column(db.String(80), nullable=True, default=None)
    code_hash = db.Column(db.String(128), nullable=False)
    code_expires_at = db.Column(db.DateTime, nullable=False)
    attempts_remaining = db.Column(db.Integer, nullable=False, default=5)
    resend_count = db.Column(db.Integer, nullable=False, default=0)
    last_sent_at = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False)


class Waitlist(db.Model):
    """A waitlist signup and its approval state.

    Lifecycle: pending → approved (owner minted + emailed a one-time
    invite code) → registered (code consumed when the account was
    created). invite_code is a ~128-bit urlsafe token bound to this row's
    email; stored plaintext so the owner can re-copy it from the admin
    page if the invite email is lost.
    """

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    status = db.Column(db.String(20), nullable=False, default="pending")
    invite_code = db.Column(db.String(64), unique=True, nullable=True, index=True)
    approved_at = db.Column(db.DateTime, nullable=True)
    code_used_at = db.Column(db.DateTime, nullable=True)

    def to_dict(self):
        return {
            "id": self.id,
            "email": self.email,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "status": self.status,
            "invite_code": self.invite_code,
            "approved_at": self.approved_at.isoformat() if self.approved_at else None,
            "code_used_at": self.code_used_at.isoformat() if self.code_used_at else None,
        }


# ─── Anime ───────────────────────────────────────────────────────────────────

class AnimeTitleAlias(db.Model):
    """Verified alternate names keyed to the same watchlist and detail record."""
    __tablename__ = "anime_title_alias"
    anime_id = db.Column(db.Integer, db.ForeignKey("anime.id"), primary_key=True)
    title = db.Column(db.String(300), primary_key=True)
    __table_args__ = (db.Index("ix_anime_title_alias_lower", db.func.lower(title)),)


class AnimeEdition(db.Model):
    anime_id = db.Column(db.Integer, db.ForeignKey("anime.id"), primary_key=True)
    format = db.Column(db.String(16), nullable=False)
    start_here = db.Column(db.Boolean, nullable=False)
    franchise = db.Column(db.Integer, nullable=False, index=True)


class Anime(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    mal_id = db.Column(db.Integer, unique=True, nullable=True, index=True)
    anilist_id = db.Column(db.Integer, unique=True, nullable=True, index=True)
    title = db.Column(db.String(300), nullable=False, index=True)
    title_english = db.Column(db.String(300), nullable=True)
    title_japanese = db.Column(db.String(300), nullable=True)
    synopsis = db.Column(db.Text, default="")
    api_score = db.Column(db.Float, nullable=True)  # score from MAL/AniList
    popularity = db.Column(db.Integer, nullable=True)  # AniList user-list count
    year = db.Column(db.Integer, nullable=True)
    season = db.Column(db.String(20), nullable=True)  # spring, summer, fall, winter
    episodes = db.Column(db.Integer, nullable=True)
    studio = db.Column(db.String(200), nullable=True)
    image_url = db.Column(db.String(500), nullable=True)
    banner_url = db.Column(db.String(500), nullable=True)
    status = db.Column(db.String(50), default="Unknown")  # Airing, Completed, Upcoming
    source = db.Column(db.String(50), nullable=True)  # Manga, Light Novel, Original, etc
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    edition = db.relationship('AnimeEdition', uselist=False, lazy='joined')

    # Relationships
    official_genres = db.relationship("Genre", secondary=anime_genres, backref="anime_list")
    title_aliases = db.relationship("AnimeTitleAlias", cascade="all, delete-orphan")
    ratings = db.relationship("Rating", backref="anime", lazy="dynamic")
    fan_genre_votes = db.relationship("FanGenreVote", backref="anime", lazy="dynamic")

    @classmethod
    def title_relevance(cls, text):
        fields = (cls.title, cls.title_english, cls.title_japanese)
        normalized = title_key(text)
        literal_match = db.or_(*(db.func.lower(f) == text.lower() for f in fields))
        alias_match = db.func.lower(AnimeTitleAlias.title) == text.lower()
        cases = [(literal_match, 0)]
        if len(normalized) >= 2 and not any(c in text for c in "%_"):
            cases.append((db.or_(*(catalog_title_key(f) == normalized for f in fields)), 1))
            alias_match = db.or_(alias_match, catalog_title_key(AnimeTitleAlias.title) == normalized)
        aliases = db.select(AnimeTitleAlias.anime_id).where(alias_match)
        return db.case(*cases, (cls.id.in_(aliases), 2),
                       (db.or_(*(f.istartswith(text, autoescape=True) for f in fields)), 3),
                       else_=4)

    @classmethod
    def title_matches(cls, text):
        """Literal substring matching across display, native and alternate names."""
        normalized = title_key(text)
        def matches(field):
            exact = field.icontains(text, autoescape=True)
            if not normalized or len(normalized) < 2 or any(c in text for c in "%_"):
                return exact
            return db.or_(exact, catalog_title_key(field).contains(normalized, autoescape=True))
        aliases = db.select(AnimeTitleAlias.anime_id).where(matches(AnimeTitleAlias.title))
        return db.or_(
            matches(cls.title), matches(cls.title_english), matches(cls.title_japanese),
            cls.id.in_(aliases),
        )

    def get_community_score(self):
        """Average score from Bingery users (1-10 scale)."""
        avg = (
            db.session.query(db.func.avg(Rating.score))
            .filter(Rating.anime_id == self.id)
            .scalar()
        )
        return round(float(avg), 1) if avg else None

    def get_rating_count(self):
        return self.ratings.count()

    def get_fan_genres(self):
        """
        Returns aggregated fan genre votes:
        [{"genre": "Isekai", "votes": 42, "percentage": 78.5}, ...]
        Sorted by vote count descending.
        """
        return _fan_genres_by_anime([self.id]).get(self.id, [])

    def to_dict(self, include_community=True):
        data = {
            "id": self.id,
            "mal_id": self.mal_id,
            "anilist_id": self.anilist_id,
            "title": self.title,
            "title_english": self.title_english,
            "title_japanese": self.title_japanese,
            "synopsis": self.synopsis,
            "api_score": self.api_score,
            "popularity": self.popularity,
            "year": self.year,
            "season": self.season,
            "episodes": self.episodes,
            "format": self.edition.format if self.edition else None,
            "studio": self.studio,
            "image_url": self.image_url,
            "banner_url": self.banner_url,
            "status": self.status,
            "source": self.source,
            "official_genres": [g.to_dict() for g in self.official_genres],
        }
        if include_community:
            data["community_score"] = self.get_community_score()
            data["rating_count"] = self.get_rating_count()
            data["fan_genres"] = self.get_fan_genres()
        return data


# ─── Rating (1-10 score from a user for an anime) ───────────────────────────

class Rating(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    anime_id = db.Column(
        db.Integer, db.ForeignKey("anime.id"), nullable=False, index=True
    )
    score = db.Column(db.Integer, nullable=False)  # 1-10
    review = db.Column(db.Text, nullable=True)  # optional short review
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        db.UniqueConstraint("user_id", "anime_id", name="unique_user_anime_rating"),
        db.CheckConstraint("score >= 1 AND score <= 10", name="valid_score_range"),
    )

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "anime_id": self.anime_id,
            "score": self.score,
            "review": self.review,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }


# ─── Fan Genre Vote ─────────────────────────────────────────────────────────
#
# Each row = one user saying "I think this anime is [genre_tag]".
# A user can vote multiple genres per anime, but only once per genre per anime.

class FanGenreVote(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    anime_id = db.Column(
        db.Integer, db.ForeignKey("anime.id"), nullable=False, index=True
    )
    genre_tag = db.Column(db.String(60), nullable=False, index=True)
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    __table_args__ = (
        db.UniqueConstraint(
            "user_id", "anime_id", "genre_tag", name="unique_user_anime_genre_vote"
        ),
    )

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "anime_id": self.anime_id,
            "genre_tag": self.genre_tag,
            "created_at": self.created_at.isoformat(),
        }


def _fan_genres_by_anime(anime_ids):
    voters = (
        db.session.query(
            FanGenreVote.anime_id,
            db.func.count(db.distinct(FanGenreVote.user_id)).label("total"),
        )
        .filter(FanGenreVote.anime_id.in_(anime_ids))
        .group_by(FanGenreVote.anime_id)
        .subquery()
    )
    votes = db.func.count(FanGenreVote.id)
    rows = (
        db.session.query(FanGenreVote.anime_id, FanGenreVote.genre_tag, votes, voters.c.total)
        .join(voters, voters.c.anime_id == FanGenreVote.anime_id)
        .group_by(FanGenreVote.anime_id, FanGenreVote.genre_tag, voters.c.total)
        .order_by(FanGenreVote.anime_id, votes.desc(), FanGenreVote.genre_tag)
    )
    by_anime = {}
    for anime_id, tag, count, total_voters in rows:
        by_anime.setdefault(anime_id, []).append({
            "genre": tag,
            "votes": count,
            "percentage": round(count / total_voters * 100, 1),
        })
    return by_anime


def serialize_catalog_page(anime_list):
    """Attach community data to a page of anime with preloaded official genres."""
    if not anime_list:
        return []
    ids = [anime.id for anime in anime_list]
    ratings = {
        anime_id: (round(float(avg), 1), count)
        for anime_id, avg, count in db.session.query(
            Rating.anime_id, db.func.avg(Rating.score), db.func.count(Rating.id)
        ).filter(Rating.anime_id.in_(ids)).group_by(Rating.anime_id)
    }
    fan_genres = _fan_genres_by_anime(ids)
    results = []
    for anime in anime_list:
        row = anime.to_dict(include_community=False)
        row["community_score"], row["rating_count"] = ratings.get(anime.id, (None, 0))
        row["fan_genres"] = fan_genres.get(anime.id, [])
        results.append(row)
    return results


# ─── Watchlist Entry (watch status tracking) ────────────────────────────────
#
# Tracks a user's relationship with an anime independent of rating.
# Statuses: watching, completed, plan_to_watch, dropped, on_hold
# A user can have a watchlist entry without a rating (e.g. Plan to Watch)
# and a rating automatically sets status to "completed" if not already set.

WATCH_STATUSES = ["watching", "completed", "plan_to_watch", "dropped", "on_hold"]

class WatchlistEntry(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    anime_id = db.Column(
        db.Integer, db.ForeignKey("anime.id"), nullable=False, index=True
    )
    status = db.Column(db.String(20), nullable=False, default="plan_to_watch")
    episodes_watched = db.Column(db.Integer, default=0)
    is_favorite = db.Column(db.Boolean, default=False)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    user = db.relationship("User", backref=db.backref("watchlist_entries", lazy="dynamic"))
    anime = db.relationship("Anime", backref=db.backref("watchlist_entries", lazy="dynamic"))

    __table_args__ = (
        db.UniqueConstraint("user_id", "anime_id", name="unique_user_anime_watchlist"),
    )

    def to_dict(self, include_anime=False):
        data = {
            "id": self.id,
            "user_id": self.user_id,
            "anime_id": self.anime_id,
            "status": self.status,
            "episodes_watched": self.episodes_watched,
            "is_favorite": self.is_favorite,
            "notes": self.notes,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }
        if include_anime:
            data["anime"] = self.anime.to_dict(include_community=False)
            # Include user's rating if it exists
            rating = db.session.query(Rating).filter_by(
                user_id=self.user_id, anime_id=self.anime_id
            ).first()
            data["score"] = rating.score if rating else None
            # Include the fan-genres this user assigned to the anime so the
            # watchlist can show "the genres you assigned" without an extra call.
            votes = db.session.query(FanGenreVote.genre_tag).filter_by(
                user_id=self.user_id, anime_id=self.anime_id
            ).all()
            data["genres"] = [v[0] for v in votes]
        return data


class Collection(db.Model):
    __tablename__ = "collections"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    name = db.Column(db.String(80), nullable=False)
    description = db.Column(db.String(500))
    color = db.Column(db.String(16), default="amber")
    icon = db.Column(db.String(32), default="bookmark")
    is_public = db.Column(db.Boolean, default=False, nullable=False)
    share_token = db.Column(db.String(32), unique=True, nullable=True)
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())
    updated_at = db.Column(
        db.DateTime,
        default=db.func.current_timestamp(),
        onupdate=db.func.current_timestamp(),
    )

    user = db.relationship("User", backref=db.backref("collections", lazy="dynamic"))
    items = db.relationship(
        "CollectionItem",
        backref="collection",
        cascade="all, delete-orphan",
        lazy="dynamic",
    )

    def to_dict(self, include_items: bool = False, public: bool = False):
        d = {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "color": self.color,
            "icon": self.icon,
            "is_public": self.is_public,
            "items_count": self.items.count(),
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if not public:
            d["user_id"] = self.user_id
            d["share_token"] = self.share_token
        if include_items:
            d["items"] = [i.to_dict() for i in self.items]
        return d


class CollectionItem(db.Model):
    __tablename__ = "collection_items"
    __table_args__ = (
        db.UniqueConstraint("collection_id", "anime_id", name="uq_collection_anime"),
    )

    id = db.Column(db.Integer, primary_key=True)
    collection_id = db.Column(db.Integer, db.ForeignKey("collections.id"), nullable=False)
    anime_id = db.Column(db.Integer, db.ForeignKey("anime.id"), nullable=False)
    note = db.Column(db.String(500))
    added_at = db.Column(db.DateTime, default=db.func.current_timestamp())

    anime = db.relationship("Anime")

    def to_dict(self):
        return {
            "id": self.id,
            "collection_id": self.collection_id,
            "anime_id": self.anime_id,
            "note": self.note,
            "added_at": self.added_at.isoformat() if self.added_at else None,
            "anime": self.anime.to_dict(include_community=False) if self.anime else None,
        }


# ─── Episode (per-episode air dates, sub + dub) ─────────────────────────────

class Episode(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    anime_id = db.Column(
        db.Integer, db.ForeignKey("anime.id"), nullable=False, index=True
    )
    episode_number = db.Column(db.Integer, nullable=False)
    air_date_sub = db.Column(db.DateTime, nullable=True, index=True)
    air_date_dub = db.Column(db.DateTime, nullable=True, index=True)
    sub_source = db.Column(db.String(40), default="anilist")
    dub_source = db.Column(db.String(40), nullable=True)
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    anime = db.relationship(
        "Anime",
        backref=db.backref(
            "episodes_list",
            lazy="dynamic",
            cascade="all, delete-orphan",
        ),
    )

    __table_args__ = (
        db.UniqueConstraint(
            "anime_id", "episode_number", name="unique_anime_episode"
        ),
    )

    def to_dict(self):
        return {
            "id": self.id,
            "anime_id": self.anime_id,
            "episode_number": self.episode_number,
            "air_date_sub": self.air_date_sub.isoformat() if self.air_date_sub else None,
            "air_date_dub": self.air_date_dub.isoformat() if self.air_date_dub else None,
        }


# ─── DubReport (user-submitted dub air-date submissions) ────────────────────

class DubReport(db.Model):
    """User-submitted dub air-date submissions, awaiting moderation or auto-accepted."""

    id = db.Column(db.Integer, primary_key=True)
    episode_id = db.Column(
        db.Integer, db.ForeignKey("episode.id"), nullable=False, index=True
    )
    submitted_by = db.Column(
        db.Integer, db.ForeignKey("user.id"), nullable=False
    )
    air_date = db.Column(db.DateTime, nullable=False)
    status = db.Column(db.String(20), default="pending")  # pending | accepted | rejected
    note = db.Column(db.String(500), nullable=True)
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc)
    )
    reviewed_at = db.Column(db.DateTime, nullable=True)
    reviewed_by = db.Column(
        db.Integer, db.ForeignKey("user.id"), nullable=True
    )

    episode = db.relationship(
        "Episode",
        backref=db.backref(
            "dub_reports", lazy="dynamic", cascade="all, delete-orphan"
        ),
    )
    submitter = db.relationship("User", foreign_keys=[submitted_by])
    reviewer = db.relationship("User", foreign_keys=[reviewed_by])

    def to_dict(self):
        return {
            "id": self.id,
            "episode_id": self.episode_id,
            "submitted_by": self.submitted_by,
            "air_date": self.air_date.isoformat() if self.air_date else None,
            "status": self.status,
            "note": self.note,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "reviewed_at": self.reviewed_at.isoformat() if self.reviewed_at else None,
            "reviewed_by": self.reviewed_by,
        }


# ─── AniListSyncState (singleton row tracking last successful sync) ─────────

class AniListSyncState(db.Model):
    """Singleton row tracking the state of the AniList full-catalog sync."""

    id = db.Column(db.Integer, primary_key=True)
    last_page = db.Column(db.Integer, default=0)
    last_run_at = db.Column(db.DateTime, nullable=True)
    last_full_at = db.Column(db.DateTime, nullable=True)
    total_synced = db.Column(db.Integer, default=0)
    status = db.Column(db.String(20), default="idle")  # idle | running | error
    error_message = db.Column(db.Text, nullable=True)

    def to_dict(self):
        return {
            "id": self.id,
            "last_page": self.last_page,
            "last_run_at": self.last_run_at.isoformat() if self.last_run_at else None,
            "last_full_at": self.last_full_at.isoformat() if self.last_full_at else None,
            "total_synced": self.total_synced,
            "status": self.status,
            "error_message": self.error_message,
        }


def get_or_create_sync_state():
    """Return the singleton AniListSyncState row, creating it on first call."""
    state = AniListSyncState.query.order_by(AniListSyncState.id.asc()).first()
    if state is None:
        state = AniListSyncState(
            last_page=0,
            total_synced=0,
            status="idle",
        )
        db.session.add(state)
        db.session.commit()
    return state
