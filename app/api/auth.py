import hmac
from functools import wraps

from flask import current_app, request

from app.errors import AuthError


def admin_required(fn):
    """Protects admin endpoints with the X-API-Key header (value = ADMIN_API_KEY)."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        expected = current_app.config["APP_CONFIG"].admin_api_key
        if not expected:
            raise AuthError("Admin endpoints are disabled: ADMIN_API_KEY is not configured.")
        provided = request.headers.get("X-API-Key", "")
        if not hmac.compare_digest(provided.encode(), expected.encode()):
            raise AuthError("Invalid or missing X-API-Key.")
        return fn(*args, **kwargs)
    return wrapper
