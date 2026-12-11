"""Task 1: Gemini connection, errors, rate limits, credentials, logging."""
import logging

import pytest

from app.ai_models import GenerationSettings
from app.errors import ConfigurationError, ModelUnavailableError, RateLimitError, UpstreamError
from app.services.gemini_client import build_client
from app.services.gemini_service import GeminiService
from app.utils.logging_setup import SecretRedactingFilter
from tests.fakes import FakeGenAIClient, api_error, reply

SLEEPS: list[float] = []


def make(settings=None, **kw):
    client = FakeGenAIClient()
    svc = GeminiService(client, settings or GenerationSettings("main", "backup", **kw),
                        sleep=SLEEPS.append)
    return svc, client.models


def test_generate_text_passes_settings_to_gemini():
    svc, m = make(temperature=0.1, max_output_tokens=77)
    assert svc.generate_text("Hi there", system_instruction="Be brief") == "fake answer"
    call = m.generate_calls[0]
    assert call.model == "main" and call.contents == "Hi there"
    assert call.config.system_instruction == "Be brief"
    assert call.config.temperature == 0.1 and call.config.max_output_tokens == 77


def test_connection_ping():
    svc, m = make()
    m.generate_script = [reply("OK")]
    assert svc.ping() == "OK"


def test_missing_credentials_fail_fast():
    for key in ("", "   "):
        with pytest.raises(ConfigurationError, match="GEMINI_API_KEY"):
            build_client(key)


def test_client_is_built_with_key_and_timeout():
    client = build_client("AIza-test-key-0000000000000000000", timeout_s=12)
    assert client.api_key.startswith("AIza")
    assert client.http_options.timeout == 12000  # milliseconds


def test_transient_error_is_retried_then_succeeds():
    SLEEPS.clear()
    svc, m = make(max_retries=2)
    m.generate_script = [api_error(503), api_error(503), reply("finally")]
    assert svc.generate_text("q") == "finally"
    assert len(m.generate_calls) == 3 and len(SLEEPS) == 2
    assert SLEEPS[1] > SLEEPS[0]  # exponential backoff


def test_rate_limit_exhausted_maps_to_429_and_uses_fallback_model():
    svc, m = make(max_retries=1)
    m.generate_script = [api_error(429, "RESOURCE_EXHAUSTED"), api_error(429), reply("from backup")]
    assert svc.generate_text("q") == "from backup"
    assert [c.model for c in m.generate_calls] == ["main", "main", "backup"]


def test_rate_limit_without_fallback_raises_429():
    svc, m = make(GenerationSettings("main", None, max_retries=1))
    m.generate_script = [api_error(429), api_error(429)]
    with pytest.raises(RateLimitError) as ei:
        svc.generate_text("q")
    assert ei.value.status_code == 429 and ei.value.code == "rate_limited"


def test_bad_key_is_not_retried_and_hides_details():
    svc, m = make(GenerationSettings("main", "backup"))
    m.generate_script = [api_error(403, "PERMISSION_DENIED", "key AIzaSyDUMMYDUMMYDUMMYDUMMYDUMMY0000 bad")]
    with pytest.raises(UpstreamError) as ei:
        svc.generate_text("q")
    assert len(m.generate_calls) == 1               # no retry, no fallback
    assert ei.value.code == "ai_config_error"
    assert "AIza" not in ei.value.message


def test_unknown_model_falls_back():
    svc, m = make()
    m.generate_script = [api_error(404, "NOT_FOUND"), reply("ok from backup")]
    assert svc.generate_text("q") == "ok from backup"
    assert m.generate_calls[1].model == "backup"


def test_unknown_model_without_fallback_raises():
    svc, m = make(GenerationSettings("main", None))
    m.generate_script = [api_error(404)]
    with pytest.raises(ModelUnavailableError):
        svc.generate_text("q")


def test_network_failure_is_retried():
    svc, m = make(GenerationSettings("main", None, max_retries=1))
    m.generate_script = [ConnectionError("dns"), reply("back online")]
    assert svc.generate_text("q") == "back online"


def test_empty_and_blocked_responses():
    svc, m = make(GenerationSettings("main", "backup"))
    m.generate_script = [reply("", finish="STOP")]
    with pytest.raises(UpstreamError) as ei:
        svc.generate_text("q")
    assert ei.value.code == "empty_response" and len(m.generate_calls) == 1

    m.generate_script = [reply("", finish="SAFETY", block="SAFETY")]
    with pytest.raises(UpstreamError) as ei:
        svc.generate_text("q")
    assert ei.value.code == "response_blocked" and ei.value.status_code == 422


def test_truncated_answer_is_still_returned(caplog):
    svc, m = make()
    m.generate_script = [reply("partial answer", finish="MAX_TOKENS")]
    with caplog.at_level(logging.WARNING):
        assert svc.generate_text("q") == "partial answer"
    assert "cut off" in caplog.text


def test_blank_prompt_rejected():
    svc, _ = make()
    with pytest.raises(Exception, match="empty"):
        svc.generate_text("   ")


def test_api_keys_are_redacted_from_logs():
    log = logging.getLogger("redaction-test")
    records = []

    class Grab(logging.Handler):
        def emit(self, record):
            records.append(self.format(record))

    handler = Grab()
    handler.addFilter(SecretRedactingFilter(["my-custom-secret-value"]))
    log.addHandler(handler)
    log.warning("url=https://x/y?key=AIzaSyABCDEFGHIJKLMNOPQRSTUVWXYZ012345 and my-custom-secret-value")
    try:
        raise RuntimeError("failed with AIzaSyABCDEFGHIJKLMNOPQRSTUVWXYZ012345")
    except RuntimeError:
        log.exception("boom")
    assert records and all("AIza" not in r and "my-custom" not in r for r in records)
    assert "[REDACTED]" in records[0]
