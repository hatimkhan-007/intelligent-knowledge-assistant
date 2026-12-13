"""Central configuration. All settings come from environment variables."""
import os
import re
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


def parse_origins(raw: str) -> list[str]:
    """'http://localhost:3000/, https://app.example.com' -> clean origin list.
    Browsers send origins without a trailing slash, so one typed with a slash would never match."""
    return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]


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

    # KNOWLEDGE_BASE_DIR is the pre-Phase-3 name, still honoured as a fallback.
    knowledge_dir: Path = _path("KNOWLEDGE_DOCS_DIR", os.getenv("KNOWLEDGE_BASE_DIR", "./knowledge_docs"))
    max_upload_mb: int = _int("MAX_UPLOAD_MB", 10)

    # Abuse protection (requests per minute per client IP; 0 disables)
    rate_limit_chat: int = _int("RATE_LIMIT_CHAT_PER_MINUTE", 20)
    rate_limit_admin: int = _int("RATE_LIMIT_ADMIN_PER_MINUTE", 30)
    # True behind a reverse proxy such as Render, so the real client IP is read from X-Forwarded-For
    trust_proxy: bool = os.getenv("TRUST_PROXY", "false").lower() == "true"

    chunk_size: int = _int("CHUNK_SIZE", 1000)
    chunk_overlap: int = _int("CHUNK_OVERLAP", 150)
    # Retrieval quality (see README "Hallucination control"):
    top_k: int = _int("TOP_K", 5)                          # candidates fetched from ChromaDB
    max_distance: float = _float("MAX_DISTANCE", 0.65)     # absolute cosine-distance ceiling
    relative_margin: float = _float("RETRIEVAL_RELATIVE_MARGIN", 0.2)  # max gap to the best hit
    max_context_chars: int = _int("MAX_CONTEXT_CHARS", 12000)
    rag_temperature: float = _float("RAG_TEMPERATURE", 0.2)
    query_rewrite: bool = os.getenv("QUERY_REWRITE", "true").lower() == "true"
    max_history_turns: int = _int("MAX_HISTORY_TURNS", 6)
    max_message_chars: int = _int("MAX_MESSAGE_CHARS", 2000)

    cors_origins: list = field(default_factory=lambda: parse_origins(os.getenv("CORS_ORIGINS", "")))
    admin_api_key: str = os.getenv("ADMIN_API_KEY", "")

    auto_ingest_on_start: bool = os.getenv("AUTO_INGEST_ON_START", "true").lower() == "true"
    # Index in a background thread so the web server answers health checks immediately
    # (a large knowledge base can take minutes to embed).
    auto_ingest_background: bool = os.getenv("AUTO_INGEST_BACKGROUND", "true").lower() == "true"
    # Documents shipped in the repository. Copied into KNOWLEDGE_DOCS_DIR on the very first boot
    # when that directory is empty (this is how a fresh persistent disk gets its starting content).
    seed_docs_dir: Path = _path("SEED_DOCS_DIR", "./knowledge_docs")
    # Where a Render persistent disk is mounted. Used only to warn about ephemeral storage.
    persistent_disk_path: str = os.getenv("PERSISTENT_DISK_PATH", "/var/data")
    on_render: bool = os.getenv("RENDER", "").lower() == "true"   # Render sets RENDER=true itself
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
        if self.chunk_size < 200:
            raise ConfigurationError("CHUNK_SIZE must be at least 200 characters.")
        if not 0 <= self.chunk_overlap < self.chunk_size // 2:
            raise ConfigurationError("CHUNK_OVERLAP must be between 0 and half of CHUNK_SIZE.")
        for origin in self.cors_origins:
            if origin != "*" and not re.fullmatch(r"https?://[^/\s]+", origin):
                raise ConfigurationError(
                    f"CORS_ORIGINS entry '{origin}' is not a valid origin. Use the form "
                    "https://your-frontend.example.com or http://localhost:5173 (no path).")
        if self.rate_limit_chat < 0 or self.rate_limit_admin < 0:
            raise ConfigurationError("Rate limits must be 0 (disabled) or a positive number.")
        if self.top_k < 1:
            raise ConfigurationError("TOP_K must be at least 1.")
        if not 0 < self.max_distance <= 2 or not 0 <= self.relative_margin <= 2:
            raise ConfigurationError("MAX_DISTANCE must be in (0, 2] and "
                                     "RETRIEVAL_RELATIVE_MARGIN in [0, 2] (cosine distance).")
        check_dimensions(embedding_family(self.embedding_model), self.embedding_dimensions)

    def production_check(self) -> tuple[list[str], list[str]]:
        """Return (errors, warnings) for a real (non-test) start in production.
        Errors stop the server from starting; warnings are logged once at startup."""
        errors: list[str] = []
        warnings: list[str] = []
        if self.env == "development":
            if self.on_render:
                errors.append("FLASK_ENV=development on Render. Set FLASK_ENV=production.")
            return errors, warnings
        if self.secret_key in ("dev-only-change-me", "change-me") or len(self.secret_key) < 16:
            errors.append("SECRET_KEY is missing, a placeholder or shorter than 16 characters. "
                          "Set a long random value (Render can generate one).")
        if self.admin_api_key and len(self.admin_api_key) < 16:
            errors.append("ADMIN_API_KEY is shorter than 16 characters. Use a long random value.")
        if not self.admin_api_key:
            warnings.append("ADMIN_API_KEY is empty: document upload/delete/reindex endpoints are disabled.")
        if not self.cors_origins:
            warnings.append("CORS_ORIGINS is empty: browsers will block every frontend request.")
        elif "*" in self.cors_origins:
            warnings.append("CORS_ORIGINS contains '*': any website can call this API from a browser.")
        elif all("localhost" in o or "127.0.0.1" in o for o in self.cors_origins):
            warnings.append("CORS_ORIGINS only lists localhost origins: the deployed frontend will be blocked.")
        if self.on_render:
            root = Path(self.persistent_disk_path).resolve()
            chroma = self.chroma_dir.resolve()
            if root != chroma and root not in chroma.parents:
                warnings.append(
                    f"CHROMA_PERSIST_DIR is not under {root}: unless a persistent disk is mounted there "
                    "the vector index is EPHEMERAL and is rebuilt (re-embedded) after every restart.")
        return errors, warnings
