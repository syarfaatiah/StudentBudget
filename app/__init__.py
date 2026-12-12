"""StudentBudget - Flask application factory."""
from datetime import timedelta

from flask import Flask, g, jsonify, request

from app import config
from app import db as dbm


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=config.SECRET_KEY, MAX_CONTENT_LENGTH=config.MAX_UPLOAD_BYTES + 1024 * 64,
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=config.SESSION_COOKIE_SECURE,
        PERMANENT_SESSION_LIFETIME=timedelta(days=7), JSON_SORT_KEYS=False,
    )
    if test_config:
        app.config.update(test_config)
    dbm.init_db()
    if config.ML_WARMUP and not (test_config or {}).get("TESTING"):
        import threading

        def _warm():   # train the small ML models in the background so the first dashboard load is fast
            try:
                from app.ml import category, profile, risk
                category.model(); profile.profiler(); risk.classifier()
            except Exception:
                pass
        threading.Thread(target=_warm, daemon=True).start()

    from app import security
    from app.routes import admin, api, pages
    from app.services import jobs, notifications

    @app.before_request
    def _open_db():
        g.db = dbm.connect()
        g.notify_dirty = False
        if request.path.startswith("/api/") or request.path.startswith("/telegram/"):
            return security.check_csrf()

    @app.after_request
    def _headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'")
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.teardown_request
    def _close_db(exc):
        db = g.pop("db", None)
        if db is None:
            return
        try:
            if exc is None:
                db.commit()
            else:
                db.rollback()
        finally:
            db.close()
        if exc is None and g.get("notify_dirty"):
            notifications.deliver_async()

    @app.errorhandler(404)
    def _404(e):
        if request.path.startswith("/api/"):
            return jsonify(error="Not found."), 404
        return pages.render_error(404, "Page not found")

    @app.errorhandler(413)
    def _413(e):
        return jsonify(error="File is too large (max 6 MB)."), 413

    @app.errorhandler(500)
    def _500(e):
        return jsonify(error="Something went wrong on the server."), 500

    app.jinja_env.globals["csrf_token"] = security.csrf_token
    app.register_blueprint(pages.bp)
    app.register_blueprint(api.bp)
    app.register_blueprint(admin.bp)
    jobs.start_background()
    return app
