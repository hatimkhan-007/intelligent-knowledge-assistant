"""Small in-memory sliding-window rate limiter (one per app; fine for a single gunicorn worker)."""
import threading
import time
from functools import wraps

from flask import current_app, request

from app.errors import TooManyRequestsError


class SlidingWindowLimiter:
    def __init__(self, window_s: float = 60.0, clock=time.monotonic):
        self.window = window_s
        self._clock = clock
        self._hits: dict[tuple[str, str], list[float]] = {}
        self._lock = threading.Lock()

    def check(self, bucket: str, client: str, limit: int) -> int:
        """Record a hit. Returns 0 if allowed, otherwise the seconds until the client may retry."""
        if limit <= 0:
            return 0
        now = self._clock()
        with self._lock:
            if len(self._hits) > 10_000:  # bound memory: forget clients with no recent hits
                self._hits = {k: v for k, v in self._hits.items() if v and now - v[-1] < self.window}
            recent = [t for t in self._hits.get((bucket, client), []) if now - t < self.window]
            if len(recent) >= limit:
                self._hits[(bucket, client)] = recent
                return max(1, int(self.window - (now - recent[0])) + 1)
            recent.append(now)
            self._hits[(bucket, client)] = recent
            return 0


def rate_limited(bucket: str):
    """Decorator: limit comes from config (`rate_limit_<bucket>`), per client IP."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            limit = getattr(current_app.config["APP_CONFIG"], f"rate_limit_{bucket}")
            wait = current_app.extensions["rate_limiter"].check(bucket, request.remote_addr or "?", limit)
            if wait:
                raise TooManyRequestsError("Too many requests. Please wait a moment and try again.", wait)
            return fn(*args, **kwargs)
        return wrapper
    return decorator
