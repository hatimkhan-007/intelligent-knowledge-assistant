"""Embedding generation with Gemini. Different task types improve retrieval quality."""
import logging
import math

from google import genai
from google.genai import types

from app.services.gemini_service import map_gemini_error

log = logging.getLogger(__name__)

BATCH_SIZE = 50  # stay well under the API's per-request limit


def _normalize(vec: list[float]) -> list[float]:
    # Reduced-dimension Gemini embeddings are not unit length; normalise for cosine search.
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


class EmbeddingService:
    def __init__(self, client: genai.Client, model: str, dimensions: int):
        self.client = client
        self.model = model
        self.dimensions = dimensions

    def _embed(self, texts: list[str], task_type: str) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), BATCH_SIZE):
            batch = texts[i:i + BATCH_SIZE]
            try:
                resp = self.client.models.embed_content(
                    model=self.model,
                    contents=batch,
                    config=types.EmbedContentConfig(
                        task_type=task_type,
                        output_dimensionality=self.dimensions,
                    ),
                )
            except Exception as e:
                raise map_gemini_error(e) from e
            out.extend(_normalize(list(e.values)) for e in resp.embeddings)
        return out

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts, "RETRIEVAL_DOCUMENT")

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text], "RETRIEVAL_QUERY")[0]
