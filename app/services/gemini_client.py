"""Shared plumbing for every Gemini call: client creation, error mapping and retries.

GeminiService (text) and EmbeddingService (vectors) both use this module, so credentials,
timeouts, rate-limit handling and error messages are defined exactly once.
"""
import logging
import random
import time
from typing import Callable, TypeVar

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.errors import (
    ConfigurationError,
    ModelUnavailableError,
    RateLimitError,
    UpstreamError,
)

log = logging.getLogger(__name__)

T = TypeVar("T")

_RETRYABLE_STATUS = {500, 502, 503, 504}


def build_client(api_key: str, timeout_s: float = 60.0) -> genai.Client:
    """Create the Google Gen AI client. The key is only ever read from configuration."""
    if not api_key or not api_key.strip():
        raise ConfigurationError(
            "GEMINI_API_KEY is not set. Copy .env.example to .env and add your key "
            "(free key: https://aistudio.google.com/apikey)."
        )
    # HttpOptions.timeout is expressed in milliseconds.
    return genai.Client(
        api_key=api_key.strip(),
        http_options=types.HttpOptions(timeout=int(timeout_s * 1000)),
    )


def _is_network_error(e: Exception) -> bool:
    if isinstance(e, (TimeoutError, ConnectionError)):
        return True
    # httpx / httpx2 transport errors, without importing either library here.
    module = type(e).__module__ or ""
    return module.startswith("httpx") and not isinstance(e, genai_errors.APIError)


def map_gemini_error(e: Exception) -> UpstreamError:
    """Translate SDK/network errors into our own types.

    The text returned to API clients is deliberately generic: raw Google error bodies are
    written to the server log only (the log filter also masks anything shaped like a key).
    """
    if isinstance(e, UpstreamError | ConfigurationError):
        return e  # already mapped
    if isinstance(e, genai_errors.APIError):
        status = getattr(e, "code", None)
        if status == 429:
            log.warning("Gemini rate limit / quota hit: %s", getattr(e, "status", ""))
            return RateLimitError("The AI service is busy right now. Please try again shortly.")
        if status in (401, 403) or (status == 400 and "api key" in str(e).lower()):
            log.error("Gemini rejected the credentials (HTTP %s). Check GEMINI_API_KEY.", status)
            return UpstreamError("AI service configuration error.", code="ai_config_error")
        if status == 400:
            log.error("Gemini rejected the request as invalid: %s", e)
            return UpstreamError("The AI service could not process this request.",
                                 code="ai_bad_request")
        if status == 404:
            log.error("Gemini model not found: %s", e)
            return ModelUnavailableError(
                "Configured AI model is unavailable. Check the model names in .env."
            )
        if status in _RETRYABLE_STATUS:
            log.warning("Gemini server error (HTTP %s)", status)
            err = UpstreamError("The AI service is temporarily unavailable.", code="ai_unavailable")
            err.retryable = True
            err.fallback_eligible = True
            return err
    elif _is_network_error(e):
        log.warning("Gemini network error: %s", type(e).__name__)
        err = UpstreamError("Could not reach the AI service. Please try again.", code="ai_unavailable")
        err.retryable = True
        err.fallback_eligible = True
        return err
    log.error("Gemini call failed: %s: %s", type(e).__name__, e)
    return UpstreamError("The AI service failed to respond.", code="ai_unavailable")


def call_with_retry(fn: Callable[[], T], *, retries: int, base_delay: float = 1.0,
                    max_delay: float = 20.0, sleep: Callable[[float], None] = time.sleep) -> T:
    """Run `fn`, retrying transient failures (429/5xx/network) with exponential backoff."""
    attempt = 0
    while True:
        try:
            return fn()
        except Exception as e:
            err = map_gemini_error(e)
            if err.retryable and attempt < retries:
                delay = min(max_delay, base_delay * (2 ** attempt)) + random.uniform(0, 0.25)
                log.warning("Gemini call failed (%s); retry %d/%d in %.1fs",
                            err.code, attempt + 1, retries, delay)
                sleep(delay)
                attempt += 1
                continue
            if err is e:
                raise
            raise err from e
