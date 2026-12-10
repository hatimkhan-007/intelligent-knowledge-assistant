"""Flask application factory."""
import logging

from flask import Flask
from flask_cors import CORS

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

    CORS(app, resources={r"/api/*": {"origins": cfg.cors_origins}},
         allow_headers=["Content-Type", "X-API-Key"])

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
