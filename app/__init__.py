"""Flask application factory."""
import logging
import uuid

from flask import Flask, g, request
from flask_cors import CORS
from werkzeug.middleware.proxy_fix import ProxyFix

from app.api.rate_limit import SlidingWindowLimiter
from app.api.routes import api
from app.config import Config
from app.errors import register_error_handlers
from app.utils.logging_setup import setup_logging

log = logging.getLogger(__name__)


def create_app(config: Config | None = None, services=None) -> Flask:
    """`services` can be injected (used by tests) to avoid real Gemini/Chroma calls."""
    cfg = config or Config()
    setup_logging(cfg.log_level)

    app = Flask(__name__)
    app.config["SECRET_KEY"] = cfg.secret_key
    app.config["MAX_CONTENT_LENGTH"] = cfg.max_upload_mb * 1024 * 1024
    app.config["APP_CONFIG"] = cfg
    app.extensions["rate_limiter"] = SlidingWindowLimiter()
    if cfg.trust_proxy:  # behind Render/nginx: use the real client IP for rate limiting
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    # Only the configured frontend origins may call the API from a browser.
    if not cfg.cors_origins:
        log.warning("CORS_ORIGINS is empty: browsers will block every frontend request.")
    CORS(app, resources={r"/api/*": {
        "origins": cfg.cors_origins,
        "methods": ["GET", "POST", "DELETE", "OPTIONS"],
        "allow_headers": ["Content-Type", "X-API-Key"],
        "expose_headers": ["Retry-After", "X-Request-ID"],
        "max_age": 600,
    }})

    @app.before_request
    def assign_request_id():
        g.request_id = uuid.uuid4().hex[:12]

    @app.after_request
    def add_security_headers(response):
        response.headers["X-Request-ID"] = getattr(g, "request_id", "-")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    if services is None:
        from app.services.container import build_services
        cfg.validate()
        services = build_services(cfg)
    app.extensions["services"] = services

    if cfg.auto_ingest_on_start and services.store.count() == 0:
        try:
            summary = services.ingestion.ingest_directory()
            log.info("Auto-ingest on start: %s", summary)
        except Exception:  # never block startup because indexing failed
            log.exception("Auto-ingest failed; use POST /api/documents/reindex later")

    app.register_blueprint(api)
    register_error_handlers(app)
    return app
