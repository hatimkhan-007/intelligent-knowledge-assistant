"""Custom exceptions and a single place that turns them into JSON responses."""
import logging

from flask import jsonify
from werkzeug.exceptions import HTTPException

log = logging.getLogger(__name__)


class AppError(Exception):
    status_code = 500
    code = "internal_error"

    def __init__(self, message: str, status_code: int | None = None, code: str | None = None):
        super().__init__(message)
        self.message = message
        if status_code:
            self.status_code = status_code
        if code:
            self.code = code


class ValidationError(AppError):
    status_code = 400
    code = "validation_error"


class AuthError(AppError):
    status_code = 401
    code = "unauthorized"


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class DocumentError(AppError):
    status_code = 422
    code = "document_error"


class ConfigurationError(AppError):
    """Missing or invalid server configuration (API key, model name, dimensions)."""
    status_code = 500
    code = "configuration_error"
    retryable = False
    fallback_eligible = False


class UpstreamError(AppError):
    """Gemini or ChromaDB failed.

    `retryable` tells the retry helper whether trying again can help.
    `fallback_eligible` tells GeminiService whether another model may succeed.
    """
    status_code = 502
    code = "upstream_error"
    retryable = False
    fallback_eligible = False


class RateLimitError(UpstreamError):
    status_code = 429
    code = "rate_limited"
    retryable = True
    fallback_eligible = True  # another model has its own quota


class ModelUnavailableError(UpstreamError):
    code = "ai_model_unavailable"
    fallback_eligible = True


class EmbeddingError(UpstreamError):
    code = "embedding_error"


class VectorStoreError(UpstreamError):
    code = "vector_db_error"


class EmbeddingSpaceMismatchError(VectorStoreError):
    """The stored vectors were made with a different embedding model/dimension."""
    status_code = 500
    code = "embedding_space_mismatch"


def _payload(code: str, message: str):
    return {"error": {"code": code, "message": message}}


def register_error_handlers(app):
    @app.errorhandler(AppError)
    def handle_app_error(e: AppError):
        if e.status_code >= 500:
            log.exception("Application error: %s", e.message)
        return jsonify(_payload(e.code, e.message)), e.status_code

    @app.errorhandler(HTTPException)
    def handle_http(e: HTTPException):
        code = (e.name or "error").lower().replace(" ", "_")
        return jsonify(_payload(code, e.description)), e.code

    @app.errorhandler(Exception)
    def handle_unexpected(e: Exception):
        log.exception("Unhandled exception")
        return jsonify(_payload("internal_error", "Something went wrong on the server.")), 500
