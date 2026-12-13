"""Flask application factory."""
import logging
import threading
import time
import uuid

from flask import Flask, g, request
from flask_cors import CORS
from werkzeug.middleware.proxy_fix import ProxyFix

from app.api.rate_limit import SlidingWindowLimiter
from app.api.routes import api
from app.config import Config
from app.errors import register_error_handlers
from app.startup import seed_knowledge_dir, start_indexing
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
    app.extensions["indexing"] = threading.Event()   # set while documents are being indexed
    if cfg.trust_proxy:  # behind Render/nginx: use the real client IP for rate limiting
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    # Only the configured frontend origins may call the API from a browser.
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
        g.started = time.perf_counter()

    @app.after_request
    def add_security_headers(response):
        response.headers["X-Request-ID"] = getattr(g, "request_id", "-")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        # One structured access line per request (Gunicorn's own access log is disabled).
        # Health checks arrive every few seconds, so they are logged at DEBUG only.
        elapsed_ms = (time.perf_counter() - getattr(g, "started", time.perf_counter())) * 1000
        level = logging.DEBUG if request.path == "/api/health" else logging.INFO
        log.log(level, "%s %s -> %s %.0fms rid=%s", request.method, request.path,
                response.status_code, elapsed_ms, getattr(g, "request_id", "-"))
        return response

    real_start = services is None
    if real_start:
        from app.errors import ConfigurationError
        from app.services.container import build_services
        cfg.validate()
        errors, warnings = cfg.production_check()
        for w in warnings:
            log.warning("Config: %s", w)
        if errors:
            raise ConfigurationError("Unsafe production configuration: " + " ".join(errors))
        services = build_services(cfg)
        log.info("Starting env=%s chat_model=%s embedding_model=%s chroma_dir=%s knowledge_dir=%s",
                 cfg.env, cfg.chat_model, cfg.embedding_model, cfg.chroma_dir, cfg.knowledge_dir)
    app.extensions["services"] = services

    if real_start:
        seed_knowledge_dir(cfg.seed_docs_dir, cfg.knowledge_dir, cfg.allowed_extensions)
    if cfg.auto_ingest_on_start and services.store.count() == 0:
        start_indexing(app, services, cfg.auto_ingest_background)
    else:
        log.info("Vector store holds %d chunk(s); skipping auto-ingest.", services.store.count())

    app.register_blueprint(api)
    register_error_handlers(app)
    return app
