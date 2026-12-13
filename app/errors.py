"""Custom exceptions and a single place that turns them into JSON responses."""
import logging

from flask import g, jsonify, has_request_context
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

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


class UnsupportedFileTypeError(AppError):
    status_code = 415
    code = "unsupported_media_type"


class TooManyRequestsError(AppError):
    """The caller exceeded the per-minute rate limit."""
    status_code = 429
    code = "too_many_requests"

    def __init__(self, message: str, retry_after: int = 60):
        super().__init__(message)
        self.retry_after = retry_after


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
    """Every error has the same shape. `request_id` lets a user quote a failure to the admin,
    who can find the matching (detailed) log line - details are never sent to the client."""
    body = {"code": code, "message": message}
    if has_request_context() and getattr(g, "request_id", None):
        body["request_id"] = g.request_id
    return {"error": body}


def register_error_handlers(app):
    @app.errorhandler(AppError)
    def handle_app_error(e: AppError):
        if e.status_code >= 500:
            log.exception("Application error [%s]: %s", getattr(g, "request_id", "-"), e.message)
        response = jsonify(_payload(e.code, e.message))
        response.status_code = e.status_code
        if isinstance(e, TooManyRequestsError):
            response.headers["Retry-After"] = str(e.retry_after)
        return response

    @app.errorhandler(RequestEntityTooLarge)
    def handle_too_large(e):
        limit = app.config.get("MAX_CONTENT_LENGTH") or 0
        return jsonify(_payload("payload_too_large",
                                f"The upload is too large. Maximum size is {limit // (1024 * 1024)} MB.")), 413

    @app.errorhandler(HTTPException)
    def handle_http(e: HTTPException):
        code = (e.name or "error").lower().replace(" ", "_")
        return jsonify(_payload(code, e.description)), e.code

    @app.errorhandler(Exception)
    def handle_unexpected(e: Exception):
        log.exception("Unhandled exception [%s]", getattr(g, "request_id", "-"))
        return jsonify(_payload("internal_error", "Something went wrong on the server.")), 500
