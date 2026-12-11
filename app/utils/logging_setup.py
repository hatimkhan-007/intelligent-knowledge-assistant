import logging
import os
import re

# Google API keys look like "AIza" + 35 URL-safe characters.
_KEY_PATTERN = re.compile(r"AIza[0-9A-Za-z_\-]{20,}")
_KEY_PARAM = re.compile(r"(key=)[^&\s'\"]+", re.IGNORECASE)


class SecretRedactingFilter(logging.Filter):
    """Masks API keys in every log line, including exception messages from libraries."""

    def __init__(self, secrets: list[str] | None = None):
        super().__init__()
        self._secrets = [s for s in (secrets or []) if s and len(s) >= 8]

    def _clean(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, "[REDACTED]")
        text = _KEY_PATTERN.sub("[REDACTED]", text)
        return _KEY_PARAM.sub(r"\1[REDACTED]", text)

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # malformed format args; never crash logging
            return True
        cleaned = self._clean(message)
        if cleaned != message:
            record.msg, record.args = cleaned, None
        if record.exc_info and record.exc_info[1] is not None and not record.exc_text:
            # Pre-render the traceback so it can be cleaned too.
            record.exc_text = self._clean(logging.Formatter().formatException(record.exc_info))
        elif record.exc_text:
            record.exc_text = self._clean(record.exc_text)
        return True


def setup_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # Mask secrets on every handler, whichever library emitted the record.
    secrets = [os.getenv("GEMINI_API_KEY", ""), os.getenv("ADMIN_API_KEY", "")]
    for handler in logging.getLogger().handlers:
        if not any(isinstance(f, SecretRedactingFilter) for f in handler.filters):
            handler.addFilter(SecretRedactingFilter(secrets))
    # Keep third-party noise down
    for noisy in ("httpx", "httpx2", "httpcore", "chromadb", "urllib3", "google_genai", "google.genai"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
