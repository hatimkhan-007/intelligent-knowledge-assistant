"""Thin wrapper around the official Google Gen AI SDK (google-genai) for text generation."""
import logging

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.errors import UpstreamError

log = logging.getLogger(__name__)


def build_client(api_key: str) -> genai.Client:
    return genai.Client(api_key=api_key)


def map_gemini_error(e: Exception) -> UpstreamError:
    """Translate SDK errors to our own error type (never leak raw API details)."""
    if isinstance(e, genai_errors.APIError):
        status = getattr(e, "code", None)
        if status == 429:
            return UpstreamError(
                "The AI service is busy right now. Please try again shortly.",
                status_code=429, code="rate_limited",
            )
        if status in (400, 401, 403):
            log.error("Gemini rejected request (%s): %s", status, e)
            return UpstreamError("AI service configuration error.", code="ai_config_error")
        if status == 404:
            log.error("Gemini model not found: %s", e)
            return UpstreamError(
                "Configured AI model is unavailable. Check GEMINI_CHAT_MODEL.",
                code="ai_model_unavailable",
            )
    log.error("Gemini call failed: %s", e)
    return UpstreamError("The AI service failed to respond.", code="ai_unavailable")


class GeminiService:
    def __init__(self, client: genai.Client, model: str):
        self.client = client
        self.model = model

    def generate(self, contents: list[types.Content], system_instruction: str,
                 temperature: float = 0.3, max_output_tokens: int = 1024) -> str:
        try:
            resp = self.client.models.generate_content(
                model=self.model,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    temperature=temperature,
                    max_output_tokens=max_output_tokens,
                ),
            )
        except Exception as e:  # SDK raises several error types
            raise map_gemini_error(e) from e

        text = (resp.text or "").strip()
        if not text:
            raise UpstreamError(
                "The AI returned an empty response. Please rephrase your question.",
                code="empty_response",
            )
        return text

    def list_models(self) -> list[str]:
        try:
            return [m.name for m in self.client.models.list()]
        except Exception as e:
            raise map_gemini_error(e) from e
