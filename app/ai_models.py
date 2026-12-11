"""Model configuration only - no API calls and no business logic live here.

Everything that depends on *which* Gemini model is used is described in this file, so
switching models is a configuration change (.env) and, for a brand new embedding family,
one entry in EMBEDDING_FAMILIES.
"""
from dataclasses import dataclass

from app.errors import ConfigurationError


@dataclass(frozen=True)
class GenerationSettings:
    """Settings for text generation (the chat model)."""
    model: str
    fallback_model: str | None = None
    temperature: float = 0.3
    max_output_tokens: int = 2048  # Gemini 3 models spend part of this budget on thinking
    timeout_s: float = 60.0
    max_retries: int = 2


@dataclass(frozen=True)
class EmbeddingFamily:
    """How a family of embedding models wants to be called."""
    prefix: str                   # model id prefix, e.g. "gemini-embedding-2"
    uses_task_type: bool          # True -> EmbedContentConfig(task_type=...)
    uses_text_prefix: bool        # True -> task instruction is written into the text itself
    needs_normalization: bool     # True -> reduced-size vectors must be L2-normalised by us
    min_dimensions: int = 128
    max_dimensions: int = 3072


# Verified against the Gemini API docs (Dec 2026):
#  * gemini-embedding-2   : task_type is NOT allowed; use text prefixes; auto-normalised.
#  * gemini-embedding-001 : task_type supported; vectors below 3072 dims need normalising.
# Longest prefix first so "gemini-embedding-001" never matches a shorter family by accident.
EMBEDDING_FAMILIES: tuple[EmbeddingFamily, ...] = (
    EmbeddingFamily("gemini-embedding-2", uses_task_type=False, uses_text_prefix=True,
                    needs_normalization=False),
    EmbeddingFamily("gemini-embedding-001", uses_task_type=True, uses_text_prefix=False,
                    needs_normalization=True),
)

# gemini-embedding-001 task types (the retrieval pair is what a RAG chatbot needs).
TASK_DOCUMENT = "RETRIEVAL_DOCUMENT"
TASK_QUERY = "RETRIEVAL_QUERY"

# gemini-embedding-2 text prefixes (asymmetric retrieval, from the official docs).
PREFIX_QUERY = "task: search result | query: {text}"
PREFIX_DOCUMENT = "title: none | text: {text}"


def embedding_family(model: str) -> EmbeddingFamily:
    """Return call rules for `model`, or fail early with a clear message."""
    for family in EMBEDDING_FAMILIES:
        if model.startswith(family.prefix):
            return family
    supported = ", ".join(f.prefix for f in EMBEDDING_FAMILIES)
    raise ConfigurationError(
        f"Unsupported embedding model '{model}'. Supported families: {supported}. "
        "Set GEMINI_EMBEDDING_MODEL in .env."
    )


def check_dimensions(family: EmbeddingFamily, dimensions: int) -> None:
    if not family.min_dimensions <= dimensions <= family.max_dimensions:
        raise ConfigurationError(
            f"EMBEDDING_DIMENSIONS={dimensions} is outside the supported range "
            f"{family.min_dimensions}-{family.max_dimensions} (recommended: 768, 1536 or 3072)."
        )
