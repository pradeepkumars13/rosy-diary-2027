"""ROSY DIARY — Flask Application Factory (Focused Edition).

Includes:
- Authentication & Profile
- Dashboard
- Photo Memories & Albums
- Timeline 2027
- Daily Journal
- Achievements
"""

from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_file
from flask_login import current_user, login_required
from sqlalchemy import event
from sqlalchemy.engine import Engine

from app.extensions import csrf, db, login_manager
from config import CONFIG_BY_NAME, WRITABLE_BASE_DIR, DevelopmentConfig, IS_SERVERLESS


@event.listens_for(Engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
    if dbapi_connection.__class__.__module__.startswith("sqlite3"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def create_app(config_name: str | None = None) -> Flask:
    env_name = (config_name or os.getenv("FLASK_ENV", "development")).strip().lower()
    config_class = CONFIG_BY_NAME.get(env_name, DevelopmentConfig)

    flask_kwargs: dict[str, object] = {"instance_relative_config": True}
    if IS_SERVERLESS:
        flask_kwargs["instance_path"] = str(WRITABLE_BASE_DIR / "instance")

    app = Flask(__name__, **flask_kwargs)
    app.config.from_object(config_class)

    if env_name == "production" and not app.config.get("SECRET_KEY"):
        raise RuntimeError("SECRET_KEY must be set in the environment for production.")

    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    from app import models  # noqa: F401
    from app.models import Media, User

    @login_manager.user_loader
    def load_user(user_id: str) -> User | None:
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    from app.achievements import achievements_bp
    from app.auth import auth_bp
    from app.dashboard import dashboard_bp
    from app.journal import journal_bp
    from app.memories import memories_bp

    app.register_blueprint(dashboard_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(memories_bp)
    app.register_blueprint(journal_bp)
    app.register_blueprint(achievements_bp)

    # Skip db.create_all() on Vercel production cold starts (schema already exists in Postgres).
    # Set AUTO_INIT_DB=1 once if provisioning a brand-new empty production database.
    run_create_all = (not IS_SERVERLESS) or (env_name != "production") or (os.getenv("AUTO_INIT_DB") == "1")
    if run_create_all:
        with app.app_context():
            db.create_all()

    @app.cli.command("init-db")
    def init_db_command() -> None:
        db.create_all()
        print("ROSY DIARY database initialized.")

    # Cache content-hash versions of static files once at startup (works even when mtimes are frozen on Vercel)
    static_root = Path(app.static_folder or "")
    asset_hashes: dict[str, str] = {}
    for rel in ("css/style.css", "js/theme.js", "js/app.js"):
        p = static_root / rel
        if p.is_file():
            asset_hashes[rel] = hashlib.sha256(p.read_bytes()).hexdigest()[:10]

    @app.context_processor
    def inject_app_metadata() -> dict[str, object]:
        def asset_v(rel_path: str) -> str:
            if app.debug:
                try:
                    return str(int((static_root / rel_path).stat().st_mtime))
                except OSError:
                    return "1"
            return asset_hashes.get(rel_path, "1")

        return {
            "app_name": app.config["APP_NAME"],
            "app_year": app.config["APP_YEAR"],
            "app_tagline": app.config["APP_TAGLINE"],
            "asset_v": asset_v,
        }

    from app.services.access_service import can_view_media
    from app.services.storage_service import get_storage_backend

    @app.route("/media/<int:media_id>")
    @login_required
    def serve_media(media_id: int):
        media = db.session.get(Media, media_id) or abort(404)
        if not can_view_media(current_user, media):
            abort(403)

        variant = (request.args.get("variant") or "full").lower()
        key = media.thumb_storage_key if (variant == "thumb" and media.thumb_storage_key) else media.storage_key
        mime = media.mime_type
        if variant == "thumb" and media.thumb_storage_key:
            mime = "image/png" if key.endswith(".png") else "image/jpeg"

        backend = get_storage_backend(media.storage_backend)
        try:
            local_path = backend.get_local_path(key)
            if local_path is not None:
                resp = send_file(local_path, mimetype=mime, conditional=True)
            else:
                raw = backend.read_bytes(key)
                resp = send_file(io.BytesIO(raw), mimetype=mime)
        except FileNotFoundError:
            abort(404)

        resp.headers["Cache-Control"] = "private, max-age=3600"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        return resp

    @app.route("/health")
    def health():
        uri = str(app.config.get("SQLALCHEMY_DATABASE_URI", ""))
        db_kind = "postgresql" if uri.startswith("postgresql") else "sqlite"
        storage_kind = get_storage_backend().name
        return jsonify(
            {
                "status": "ok",
                "app": app.config["APP_NAME"],
                "year": app.config["APP_YEAR"],
                "environment": app.config.get("ENV_NAME", env_name),
                "database": db_kind,
                "storage": storage_kind,
            }
        )

    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        # Cache versioned static assets aggressively at browser & Vercel Edge CDN
        if not app.debug and request.path.startswith("/static/") and response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response

    @app.errorhandler(403)
    def forbidden(_err):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(_err):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def internal_error(_err):
        db.session.rollback()
        return render_template("errors/500.html"), 500

    return app
