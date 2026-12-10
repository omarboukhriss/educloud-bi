"""EduCloud BI - application factory."""
import logging
import os

from flask import Flask, g, jsonify, request, send_from_directory

from .config import Config
from .db import Database
from .errors import register_error_handlers


def create_app(overrides=None):
    cfg = Config(overrides or {})
    app = Flask(__name__, static_folder=None)
    app.config["EC"] = cfg
    app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024
    app.json.sort_keys = False
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app.extensions["db"] = Database(cfg.DATABASE_URL)
    app.extensions["cache"] = {}
    register_error_handlers(app)

    from .security import csrf_protect
    from .api import register_blueprints
    register_blueprints(app)

    @app.before_request
    def _before():
        if request.path.startswith("/api/"):
            return csrf_protect()

    @app.after_request
    def _after(resp):
        conn = g.get("conn")
        if conn is not None:
            if resp.status_code < 400:
                # Any successful write invalidates the cached analytics of that school.
                if request.method in ("POST", "PUT", "PATCH", "DELETE") and g.get("school_id"):
                    conn.execute("UPDATE schools SET data_version = data_version + 1 WHERE id = ?", (g.school_id,))
                conn.commit()
            else:
                conn.rollback()
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' data: https://fonts.gstatic.com; img-src 'self' data:; "
            f"connect-src 'self' {cfg.API_URL}; frame-ancestors 'none'; base-uri 'self'"
        )
        if request.path.startswith("/api/"):
            resp.headers.setdefault("Cache-Control", "no-store")
        origin = request.headers.get("Origin")
        if origin and origin in cfg.CORS_ORIGINS:
            resp.headers.update({
                "Access-Control-Allow-Origin": origin,
                "Access-Control-Allow-Credentials": "true",
                "Access-Control-Allow-Headers": "Content-Type, X-Requested-With, X-School-Id",
                "Access-Control-Allow-Methods": "GET, POST, PUT, PATCH, DELETE, OPTIONS",
                "Vary": "Origin",
            })
        return resp

    @app.teardown_appcontext
    def _teardown(exc):
        conn = g.pop("conn", None)
        if conn is not None:
            if exc is not None:
                conn.rollback()
            conn.close()

    @app.get("/api/health")
    def health():
        from .db import db
        db().scalar("SELECT 1")
        return jsonify(status="ok", database=app.extensions["db"].dialect)

    # Single-container mode: serve the built frontend. The frontend can also be hosted separately.
    dist = os.path.abspath(cfg.FRONTEND_DIST)

    @app.get("/")
    @app.get("/<path:path>")
    def spa(path="index.html"):
        if path.startswith("api/"):
            return jsonify(error="Resource not found"), 404
        if path == "config.js":
            return app.response_class(f"window.EDUCLOUD_API_URL = {cfg.API_URL!r};", mimetype="application/javascript")
        if os.path.isfile(os.path.join(dist, path)):
            return send_from_directory(dist, path)
        if os.path.isfile(os.path.join(dist, "index.html")):
            return send_from_directory(dist, "index.html")
        return jsonify(error="Frontend not built. Run: cd frontend && npm install && npm run build"), 404

    return app
