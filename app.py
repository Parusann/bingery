"""
Bingery — Flask API + Frontend Server
Run locally:  python app.py
Production:   gunicorn app:app
Seed:         python seed.py
"""

import os

# Load .env BEFORE importing anything that reads os.environ — utils.ai_provider,
# config.Config, and several blueprints resolve config at module top.
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:  # pragma: no cover — dotenv is optional in prod
    pass

from flask import Flask, jsonify, send_from_directory, request as flask_request
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from werkzeug.exceptions import NotFound

from config import Config
from models import db


def _ensure_waitlist_columns() -> None:
    """Add the approval-loop columns to a pre-existing waitlist table.

    db.create_all() creates missing tables but never adds columns to
    existing ones, and the production SQLite file predates the approval
    fields. Idempotent: checks what's there before altering.
    """
    from sqlalchemy import inspect, text

    existing = {c["name"] for c in inspect(db.engine).get_columns("waitlist")}
    ddl = {
        "status": (
            "ALTER TABLE waitlist ADD COLUMN status VARCHAR(20) "
            "NOT NULL DEFAULT 'pending'"
        ),
        "invite_code": "ALTER TABLE waitlist ADD COLUMN invite_code VARCHAR(64)",
        # TIMESTAMP (not DATETIME) so the same DDL is valid on Postgres too.
        "approved_at": "ALTER TABLE waitlist ADD COLUMN approved_at TIMESTAMP",
        "code_used_at": "ALTER TABLE waitlist ADD COLUMN code_used_at TIMESTAMP",
    }
    with db.engine.begin() as conn:
        for column, stmt in ddl.items():
            if column not in existing:
                conn.execute(text(stmt))
        conn.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_waitlist_invite_code "
                "ON waitlist (invite_code)"
            )
        )


def _static_root() -> str:
    frontend = os.path.join(os.path.abspath(os.path.dirname(__file__)), "frontend", "dist")
    if os.path.isdir(frontend) and os.path.exists(os.path.join(frontend, "index.html")):
        return frontend
    return os.path.join(os.path.abspath(os.path.dirname(__file__)), "static")


def create_app(config_class=Config):
    root = _static_root()
    # The SPA route owns file delivery so missing assets and client-side
    # navigation can produce different responses.
    app = Flask(__name__, static_folder=None)
    app.config.from_object(config_class)

    # ── Extensions ────────────────────────────────────────────────────────
    db.init_app(app)
    # CORS_ORIGINS is config-driven (env CORS_ORIGINS, comma-separated).
    # Dev defaults to '*'; production refuses to boot with that (see config.py).
    CORS(
        app,
        resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}},
        supports_credentials=False,
    )
    JWTManager(app)

    # ── Blueprints ────────────────────────────────────────────────────────
    from routes.auth import auth_bp, bcrypt as auth_bcrypt
    from routes.anime import anime_bp
    from routes.ratings import ratings_bp
    from routes.anilist import anilist_bp
    from routes.chatbot import chatbot_bp
    from routes.recommend import recommend_bp
    from routes.watchlist import watchlist_bp
    from routes.waitlist import waitlist_bp
    from routes.search import search_bp
    from routes.collections import collections_bp
    from routes.stats import stats_bp
    from routes.activity import activity_bp
    from routes.seasonal import seasonal_bp
    from routes.compare import compare_bp
    from routes.schedule import schedule_bp
    from routes.dub_reports import dub_reports_bp
    from routes.admin import admin_bp

    auth_bcrypt.init_app(app)
    from routes.contributions import bp as contributions_bp
    from routes import taste_preview
    app.register_blueprint(contributions_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(anime_bp)
    app.register_blueprint(ratings_bp)
    app.register_blueprint(anilist_bp)
    app.register_blueprint(chatbot_bp)
    app.register_blueprint(recommend_bp)
    app.register_blueprint(watchlist_bp)
    app.register_blueprint(waitlist_bp, url_prefix="/api/waitlist")
    app.register_blueprint(search_bp)
    app.register_blueprint(collections_bp, url_prefix="/api/collections")
    app.register_blueprint(stats_bp, url_prefix="/api/stats")
    app.register_blueprint(activity_bp, url_prefix="/api/activity")
    app.register_blueprint(seasonal_bp, url_prefix="/api/seasonal")
    app.register_blueprint(compare_bp, url_prefix="/api/compare")
    from routes import calendar_feed
    app.register_blueprint(schedule_bp, url_prefix="/api")
    app.register_blueprint(dub_reports_bp, url_prefix="/api/dub-reports")
    app.register_blueprint(admin_bp, url_prefix="/api/admin")

    # ── Health check ──────────────────────────────────────────────────────
    @app.route("/api/health", methods=["GET"])
    def health():
        return jsonify({"status": "ok", "service": "bingery-api"}), 200

    @app.get("/api/catalog/open-data.jsonl.gz")
    def catalog_open_data():
        return send_from_directory("/data/catalog-attribution", "open-data.jsonl.gz",
                                   as_attachment=True, mimetype="application/gzip")

    # ── Serve frontend (SPA with fallback) ────────────────────────────────
    @app.route("/", defaults={"path": ""})
    @app.route("/<path:path>")
    def spa(path: str):
        # Unknown /api/* requests must not fall through to the SPA shell —
        # return a JSON 404 so API clients never receive a 200 index.html.
        if path == "api" or path.startswith("api/"):
            return jsonify({"error": "Not found."}), 404
        if path:
            try:
                return send_from_directory(root, path)
            except NotFound:
                if path.startswith("assets/") or os.path.splitext(path)[1]:
                    raise
        try:
            return send_from_directory(root, "index.html")
        except NotFound:
            return jsonify({"error": "The frontend build is missing. Run npm run build in frontend."}), 503

    # ── Error handlers ────────────────────────────────────────────────────
    @app.errorhandler(404)
    def not_found(e):
        if flask_request.path == "/api" or flask_request.path.startswith("/api/"):
            return jsonify({"error": "Not found."}), 404
        return e

    @app.errorhandler(405)
    def method_not_allowed(e):
        if flask_request.path == "/api" or flask_request.path.startswith("/api/"):
            return jsonify({"error": "Method not allowed."}), 405
        return e

    @app.errorhandler(500)
    def server_error(e):
        return jsonify({"error": "Internal server error."}), 500

    # ── CLI: one-off owner-account seed ───────────────────────────────────
    @app.cli.command("seed-owner")
    def seed_owner():
        """Create the solo-owner account (OWNER_EMAIL) so the waitlist admin
        page has a login. The password comes from OWNER_INITIAL_PASSWORD —
        provided out of band, never committed; rotate it after first login.
        Idempotent: an existing owner account is never modified."""
        from models import User
        from routes.auth import bcrypt as owner_bcrypt

        email = app.config["OWNER_EMAIL"]
        password = os.environ.get("OWNER_INITIAL_PASSWORD", "")
        if len(password) < 6:
            raise SystemExit(
                "OWNER_INITIAL_PASSWORD must be set (min 6 chars, the same "
                "rule register applies); refusing to seed."
            )
        existing = db.session.query(User).filter_by(email=email).first()
        if existing is not None:
            print(f"Owner account {email} already exists (id={existing.id}); nothing to do.")
            return
        username = os.environ.get("OWNER_USERNAME", "").strip() or email.split("@", 1)[0]
        user = User(
            username=username,
            email=email,
            password_hash=owner_bcrypt.generate_password_hash(password).decode("utf-8"),
        )
        db.session.add(user)
        db.session.commit()
        print(f"Seeded owner account {email} (username={username}, id={user.id}).")

    # Create tables on first run
    with app.app_context():
        db.create_all()
        _ensure_waitlist_columns()

    return app


# Create app instance for gunicorn (must be module-level)
app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("FLASK_PORT", "5000"))
    debug = os.environ.get("FLASK_DEBUG", "").strip().lower() in ("1", "true", "yes")
    print(f"\n  Bingery running at http://localhost:{port}")
    print(f"  Frontend:  http://localhost:{port}/")
    print(f"  API:       http://localhost:{port}/api/health")
    print()
    app.run(debug=debug, port=port)
