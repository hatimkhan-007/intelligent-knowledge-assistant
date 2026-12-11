"""Central configuration. All settings come from environment variables."""
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


def _path(name: str, default: str) -> Path:
    p = Path(os.getenv(name, default))
    return p if p.is_absolute() else (BASE_DIR / p).resolve()


@dataclass(frozen=True)
class Config:
    env: str = os.getenv("FLASK_ENV", "production")
    secret_key: str = os.getenv("SECRET_KEY", "dev-only-change-me")
    log_level: str = os.getenv("LOG_LEVEL", "INFO").upper()

    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    chat_model: str = os.getenv("GEMINI_CHAT_MODEL", "gemini-3.8-flash")
    fallback_chat_model: str = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite")
    chat_temperature: float = _float("GEMINI_TEMPERATURE", 0.3)
    chat_max_output_tokens: int = _int("GEMINI_MAX_OUTPUT_TOKENS", 2048)
    gemini_timeout_s: float = _float("GEMINI_TIMEOUT_SECONDS", 60.0)
    gemini_max_retries: int = _int("GEMINI_MAX_RETRIES", 2)
    embedding_model: str = os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-2")
    embedding_dimensions: int = _int("EMBEDDING_DIMENSIONS", 768)
    embedding_batch_size: int = _int("EMBEDDING_BATCH_SIZE", 50)

    chroma_dir: Path = _path("CHROMA_PERSIST_DIR", "./data/chroma")
    chroma_collection: str = os.getenv("CHROMA_COLLECTION", "fyp_knowledge")

    knowledge_dir: Path = _path("KNOWLEDGE_BASE_DIR", "./knowledge_base")
    max_upload_mb: int = _int("MAX_UPLOAD_MB", 10)

    chunk_size: int = _int("CHUNK_SIZE", 1000)
    chunk_overlap: int = _int("CHUNK_OVERLAP", 150)
    top_k: int = _int("TOP_K", 4)
    max_distance: float = _float("MAX_DISTANCE", 0.65)
    max_history_turns: int = _int("MAX_HISTORY_TURNS", 6)
    max_message_chars: int = _int("MAX_MESSAGE_CHARS", 2000)

    cors_origins: list = field(
        default_factory=lambda: [
            o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()
        ]
    )
    admin_api_key: str = os.getenv("ADMIN_API_KEY", "")

    auto_ingest_on_start: bool = os.getenv("AUTO_INGEST_ON_START", "true").lower() == "true"
    assistant_name: str = os.getenv("ASSISTANT_NAME", "FYP Assistant")
    assistant_scope: str = os.getenv(
        "ASSISTANT_SCOPE",
        "the project's website, its features and the topics covered in its knowledge base",
    )

    allowed_extensions: tuple = (".pdf", ".txt")

    def validate(self) -> None:
        """Raise early with a clear message if required settings are missing."""
        from app.ai_models import check_dimensions, embedding_family
        from app.errors import ConfigurationError

        if not self.gemini_api_key.strip():
            raise ConfigurationError(
                "GEMINI_API_KEY is not set. Copy .env.example to .env and add your key."
            )
        if self.chunk_overlap >= self.chunk_size:
            raise ConfigurationError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE.")
        check_dimensions(embedding_family(self.embedding_model), self.embedding_dimensions)
