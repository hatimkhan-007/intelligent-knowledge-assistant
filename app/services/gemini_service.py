"""Text generation with Gemini (official google-genai SDK).

Only generation lives here. Credentials, retries and error mapping come from
gemini_client; model names and limits come from ai_models.GenerationSettings.
"""
import logging
import time
from typing import Callable

from google import genai
from google.genai import types

from app.ai_models import GenerationSettings
from app.errors import UpstreamError
from app.services.gemini_client import call_with_retry, map_gemini_error

log = logging.getLogger(__name__)


def _finish_reason(resp) -> str:
    try:
        reason = resp.candidates[0].finish_reason
    except (AttributeError, IndexError, TypeError):
        return ""
    return getattr(reason, "name", str(reason or ""))


def _block_reason(resp) -> str:
    feedback = getattr(resp, "prompt_feedback", None)
    reason = getattr(feedback, "block_reason", None)
    return getattr(reason, "name", str(reason)) if reason else ""


class GeminiService:
    def __init__(self, client: genai.Client, settings: GenerationSettings,
                 sleep: Callable[[float], None] = time.sleep):
        self.client = client
        self.settings = settings
        self._sleep = sleep

    @property
    def model(self) -> str:
        return self.settings.model

    # ---- public ----------------------------------------------------------
    def generate(self, contents: list[types.Content] | str, system_instruction: str | None = None,
                 temperature: float | None = None, max_output_tokens: int | None = None) -> str:
        """Generate a reply. Tries the primary model, then the fallback model if one is set
        and the failure is one another model could avoid (overload, quota, unknown model)."""
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=self.settings.temperature if temperature is None else temperature,
            max_output_tokens=max_output_tokens or self.settings.max_output_tokens,
        )
        models = [self.settings.model]
        if self.settings.fallback_model and self.settings.fallback_model != self.settings.model:
            models.append(self.settings.fallback_model)

        last_error: UpstreamError | None = None
        for index, model in enumerate(models):
            try:
                return self._generate_once(model, contents, config)
            except UpstreamError as e:
                last_error = e
                has_next = index < len(models) - 1
                if has_next and e.fallback_eligible:
                    log.warning("Model %s failed (%s); falling back to %s",
                                model, e.code, models[index + 1])
                    continue
                raise
        raise last_error  # pragma: no cover - loop always returns or raises

    def generate_text(self, prompt: str, system_instruction: str | None = None, **kwargs) -> str:
        """Convenience wrapper: one plain-text prompt in, one plain-text answer out."""
        if not prompt or not prompt.strip():
            from app.errors import ValidationError
            raise ValidationError("Prompt must not be empty.")
        return self.generate(prompt.strip(), system_instruction, **kwargs)

    def ping(self) -> str:
        """Cheap connectivity/credential check used by scripts and health tooling."""
        return self.generate_text("Reply with the single word: OK", max_output_tokens=256)

    def list_models(self) -> list[str]:
        try:
            return call_with_retry(lambda: [m.name for m in self.client.models.list()],
                                   retries=self.settings.max_retries, sleep=self._sleep)
        except Exception as e:
            raise map_gemini_error(e) from e

    # ---- internals -------------------------------------------------------
    def _generate_once(self, model: str, contents, config: types.GenerateContentConfig) -> str:
        started = time.monotonic()
        resp = call_with_retry(
            lambda: self.client.models.generate_content(model=model, contents=contents, config=config),
            retries=self.settings.max_retries, sleep=self._sleep,
        )
        text = (getattr(resp, "text", None) or "").strip()
        reason = _finish_reason(resp)
        log.info("Gemini %s answered in %.2fs (finish=%s, chars=%d)",
                 model, time.monotonic() - started, reason or "n/a", len(text))

        if text:
            if reason == "MAX_TOKENS":
                log.warning("Answer from %s was cut off by max_output_tokens; consider raising it", model)
            return text

        blocked = _block_reason(resp)
        if blocked or reason in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII"):
            log.warning("Gemini blocked the response (block=%s finish=%s)", blocked, reason)
            raise UpstreamError(
                "The AI could not answer that request. Please rephrase your question.",
                status_code=422, code="response_blocked",
            )
        if reason == "MAX_TOKENS":
            log.error("Model %s used its whole output budget before writing text; raise "
                      "GEMINI_MAX_OUTPUT_TOKENS", model)
        raise UpstreamError(
            "The AI returned an empty response. Please rephrase your question.",
            code="empty_response",
        )
