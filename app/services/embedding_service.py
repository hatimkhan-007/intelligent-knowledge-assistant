"""Embedding generation with Gemini.

Document chunks and user questions must be embedded *asymmetrically* for good retrieval.
How that is requested depends on the model family (see ai_models.EMBEDDING_FAMILIES):
  * gemini-embedding-001 -> EmbedContentConfig(task_type=RETRIEVAL_DOCUMENT / RETRIEVAL_QUERY)
  * gemini-embedding-2   -> task_type is rejected; the task is written as a text prefix instead
Every vector returned from this class has exactly `self.dimensions` numbers and unit length.
"""
import logging
import math
import time
from typing import Callable

from google import genai
from google.genai import types

from app.ai_models import (
    PREFIX_DOCUMENT,
    PREFIX_QUERY,
    TASK_DOCUMENT,
    TASK_QUERY,
    check_dimensions,
    embedding_family,
)
from app.errors import EmbeddingError, ValidationError
from app.services.gemini_client import call_with_retry, map_gemini_error

log = logging.getLogger(__name__)

DEFAULT_BATCH_SIZE = 50  # well under the API's per-request limit


def _normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0 or not math.isfinite(norm):
        raise EmbeddingError("The embedding service returned an invalid (zero or non-finite) vector.")
    return [v / norm for v in vec]


class EmbeddingService:
    def __init__(self, client: genai.Client, model: str, dimensions: int,
                 batch_size: int = DEFAULT_BATCH_SIZE, max_retries: int = 2,
                 sleep: Callable[[float], None] = time.sleep):
        self.family = embedding_family(model)      # fails early on unknown models
        check_dimensions(self.family, dimensions)  # fails early on bad dimensions
        self.client = client
        self.model = model
        self.dimensions = dimensions
        self.batch_size = max(1, batch_size)
        self.max_retries = max_retries
        self._sleep = sleep

    # ---- public ----------------------------------------------------------
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed document chunks (stored side of retrieval)."""
        return self._embed(texts, is_query=False)

    def embed_query(self, text: str) -> list[float]:
        """Embed a user question (search side of retrieval)."""
        return self._embed([text], is_query=True)[0]

    # ---- internals -------------------------------------------------------
    def _prepare(self, text: str, is_query: bool) -> str:
        if not isinstance(text, str) or not text.strip():
            raise ValidationError("Cannot embed empty text.")
        text = text.strip()
        if self.family.uses_text_prefix:
            return (PREFIX_QUERY if is_query else PREFIX_DOCUMENT).format(text=text)
        return text

    def _config(self, is_query: bool) -> types.EmbedContentConfig:
        if self.family.uses_task_type:
            return types.EmbedContentConfig(
                task_type=TASK_QUERY if is_query else TASK_DOCUMENT,
                output_dimensionality=self.dimensions,
            )
        return types.EmbedContentConfig(output_dimensionality=self.dimensions)

    def _call(self, batch: list[str], is_query: bool):
        try:
            return call_with_retry(
                lambda: self.client.models.embed_content(
                    model=self.model, contents=batch, config=self._config(is_query)),
                retries=self.max_retries, sleep=self._sleep,
            )
        except Exception as e:
            raise map_gemini_error(e) from e

    def _vectors(self, resp) -> list[list[float]]:
        out = []
        for emb in getattr(resp, "embeddings", None) or []:
            vec = list(emb.values or [])
            if len(vec) != self.dimensions:
                raise EmbeddingError(
                    f"Embedding size mismatch: expected {self.dimensions}, got {len(vec)}. "
                    "Check EMBEDDING_DIMENSIONS and GEMINI_EMBEDDING_MODEL."
                )
            out.append(_normalize(vec))
        return out

    def _embed_batch(self, batch: list[str], is_query: bool) -> list[list[float]]:
        vectors = self._vectors(self._call(batch, is_query))
        if len(vectors) == len(batch):
            return vectors
        if len(batch) == 1:
            raise EmbeddingError("The embedding service returned no embedding.")
        # Some models can merge a list into one vector; fall back to one request per text.
        log.warning("Embedding count mismatch (%d for %d inputs); retrying one by one",
                    len(vectors), len(batch))
        return [self._embed_batch([t], is_query)[0] for t in batch]

    def _embed(self, texts: list[str], is_query: bool) -> list[list[float]]:
        if not texts:
            return []
        prepared = [self._prepare(t, is_query) for t in texts]
        started = time.monotonic()
        out: list[list[float]] = []
        for i in range(0, len(prepared), self.batch_size):
            out.extend(self._embed_batch(prepared[i:i + self.batch_size], is_query))
        log.info("Embedded %d %s text(s) with %s (%d dims) in %.2fs", len(out),
                 "query" if is_query else "document", self.model, self.dimensions,
                 time.monotonic() - started)
        return out
