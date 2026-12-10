"""ChromaDB persistence layer. We supply our own Gemini embeddings, so Chroma never embeds."""
import logging
from dataclasses import dataclass

import chromadb

from app.errors import UpstreamError

log = logging.getLogger(__name__)


@dataclass
class RetrievedChunk:
    text: str
    source: str
    page: int | None
    distance: float


class ChromaService:
    def __init__(self, persist_dir, collection_name: str):
        try:
            persist_dir.mkdir(parents=True, exist_ok=True)
            self.client = chromadb.PersistentClient(path=str(persist_dir))
            self.collection = self.client.get_or_create_collection(
                name=collection_name,
                metadata={"hnsw:space": "cosine"},
                embedding_function=None,
            )
        except Exception as e:
            log.exception("ChromaDB init failed")
            raise UpstreamError("Vector database could not be initialised.", code="vector_db_error") from e

    def add_chunks(self, source: str, chunks: list[dict], embeddings: list[list[float]]) -> int:
        """Replace all chunks of `source` with the new ones (idempotent re-ingest)."""
        if not chunks:
            return 0
        try:
            self.delete_source(source)
            self.collection.add(
                ids=[f"{source}::{i}" for i in range(len(chunks))],
                documents=[c["text"] for c in chunks],
                embeddings=embeddings,
                metadatas=[
                    {"source": source, "page": c.get("page") or 0, "chunk": i}
                    for i, c in enumerate(chunks)
                ],
            )
        except Exception as e:
            log.exception("Chroma add failed")
            raise UpstreamError("Failed to store document in vector database.", code="vector_db_error") from e
        return len(chunks)

    def delete_source(self, source: str) -> None:
        try:
            self.collection.delete(where={"source": source})
        except Exception as e:
            raise UpstreamError("Failed to delete from vector database.", code="vector_db_error") from e

    def query(self, embedding: list[float], top_k: int) -> list[RetrievedChunk]:
        if self.collection.count() == 0:
            return []
        try:
            res = self.collection.query(
                query_embeddings=[embedding],
                n_results=top_k,
                include=["documents", "metadatas", "distances"],
            )
        except Exception as e:
            log.exception("Chroma query failed")
            raise UpstreamError("Vector search failed.", code="vector_db_error") from e

        chunks = []
        for doc, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
            chunks.append(RetrievedChunk(
                text=doc, source=meta.get("source", "unknown"),
                page=meta.get("page") or None, distance=float(dist),
            ))
        return chunks

    def list_sources(self) -> list[dict]:
        data = self.collection.get(include=["metadatas"])
        counts: dict[str, int] = {}
        for m in data["metadatas"] or []:
            counts[m["source"]] = counts.get(m["source"], 0) + 1
        return [{"source": s, "chunks": n} for s, n in sorted(counts.items())]

    def count(self) -> int:
        return self.collection.count()
