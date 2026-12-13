"""ChromaDB persistence layer.

We always supply our own Gemini embeddings, so Chroma never embeds anything itself.
Each chunk is stored with a unique, deterministic id and this metadata:
    filename, doc_id, page (0 = not applicable), chunk_index, chunk_id
plus optional document-level fields supplied by ingestion (content_hash, chunk_config,
file_type, title, page_count, indexed_at) which power duplicate detection.
The collection also records which embedding model/dimension filled it, and refuses to be
opened with a different one (mixed embedding spaces silently give bad search results).
"""
import functools
import hashlib
import logging
import math
from dataclasses import dataclass
from pathlib import Path

import chromadb

from app.errors import (
    AppError,
    EmbeddingSpaceMismatchError,
    NotFoundError,
    ValidationError,
    VectorStoreError,
)

log = logging.getLogger(__name__)

WRITE_BATCH = 500
SCHEMA_VERSION = 1


@dataclass
class RetrievedChunk:
    text: str
    source: str          # the filename
    page: int | None
    distance: float      # cosine distance: 0 = identical, smaller = more similar
    chunk_id: str = ""
    chunk_index: int = 0


def make_doc_id(filename: str) -> str:
    """Stable id for a document: the same filename always maps to the same id."""
    return hashlib.sha256(filename.encode("utf-8")).hexdigest()[:16]


def make_chunk_id(doc_id: str, index: int) -> str:
    return f"{doc_id}:{index:05d}"


def _guard(action: str):
    """Turn unexpected Chroma exceptions into VectorStoreError (our own errors pass through)."""
    def decorator(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except AppError:
                raise
            except Exception as e:
                log.exception("ChromaDB failed to %s", action)
                raise VectorStoreError(f"Vector database failed to {action}.") from e
        return wrapper
    return decorator


class ChromaService:
    def __init__(self, persist_dir: Path, collection_name: str, dimensions: int,
                 embedding_model: str = ""):
        self.dimensions = dimensions
        self.embedding_model = embedding_model
        self.collection_name = collection_name
        self.persist_dir = Path(persist_dir)
        self._open()

    # ---- setup -----------------------------------------------------------
    @_guard("initialise")
    def _open(self) -> None:
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(path=str(self.persist_dir))
        self.collection = self._get_or_create()
        self._check_fingerprint()
        log.info("ChromaDB ready: collection=%s chunks=%d dims=%d path=%s",
                 self.collection_name, self.collection.count(), self.dimensions, self.persist_dir)

    def _get_or_create(self):
        try:  # Chroma >= 1.0 way to choose the distance function
            return self.client.get_or_create_collection(
                name=self.collection_name, configuration={"hnsw": {"space": "cosine"}},
                embedding_function=None)
        except TypeError:  # older client without `configuration`
            return self.client.get_or_create_collection(
                name=self.collection_name, metadata={"hnsw:space": "cosine"},
                embedding_function=None)

    def _check_fingerprint(self) -> None:
        meta = dict(self.collection.metadata or {})
        stored_dims = meta.get("embedding_dimensions")
        stored_model = meta.get("embedding_model")
        if stored_dims is None:  # brand-new collection: record what will fill it
            new_meta = {**meta, "embedding_dimensions": self.dimensions,
                        "embedding_model": self.embedding_model, "schema_version": SCHEMA_VERSION}
            self.collection.modify(metadata=new_meta)
            return
        if int(stored_dims) != self.dimensions or (
                self.embedding_model and stored_model and stored_model != self.embedding_model):
            raise EmbeddingSpaceMismatchError(
                f"The vector database was built with model '{stored_model}' ({stored_dims} dims) "
                f"but the app is configured for '{self.embedding_model}' ({self.dimensions} dims). "
                "Re-index with `python -m scripts.ingest --reset`, or delete CHROMA_PERSIST_DIR."
            )

    @_guard("reset the collection")
    def reset(self) -> None:
        """Delete every stored chunk and recreate the collection with the current settings."""
        self.client.delete_collection(self.collection_name)
        self.collection = self._get_or_create()
        self._check_fingerprint()
        log.warning("ChromaDB collection %s was reset", self.collection_name)

    # ---- validation ------------------------------------------------------
    def _check_vector(self, vec: list[float]) -> None:
        if len(vec) != self.dimensions:
            raise ValidationError(
                f"Embedding has {len(vec)} dimensions but the collection uses {self.dimensions}."
            )
        if not all(math.isfinite(v) for v in vec):
            raise ValidationError("Embedding contains NaN or infinite values.")

    # ---- write -----------------------------------------------------------
    @_guard("store the document")
    def upsert_document(self, filename: str, chunks: list[dict],
                        embeddings: list[list[float]], doc_metadata: dict | None = None) -> int:
        """Insert a document, or update it in place if `filename` already exists.

        `doc_metadata` (str/int/float/bool values only) is copied onto every chunk.

        New chunks are written first and stale ones (from a longer earlier version) are removed
        afterwards, so a failure part-way never leaves the document empty.
        """
        if not chunks:
            raise ValidationError("A document needs at least one chunk.")
        if len(chunks) != len(embeddings):
            raise ValidationError("chunks and embeddings must have the same length.")
        for chunk, vec in zip(chunks, embeddings):
            if not str(chunk.get("text", "")).strip():
                raise ValidationError("Chunk text must not be empty.")
            self._check_vector(vec)

        doc_id = make_doc_id(filename)
        ids = [make_chunk_id(doc_id, i) for i in range(len(chunks))]
        extra = {k: v for k, v in (doc_metadata or {}).items() if v is not None}
        metadatas = [
            {**extra, "filename": filename, "doc_id": doc_id, "page": int(c.get("page") or 0),
             "chunk_index": i, "chunk_id": ids[i]}
            for i, c in enumerate(chunks)
        ]
        for start in range(0, len(ids), WRITE_BATCH):
            end = start + WRITE_BATCH
            self.collection.upsert(
                ids=ids[start:end],
                documents=[c["text"] for c in chunks[start:end]],
                embeddings=embeddings[start:end],
                metadatas=metadatas[start:end],
            )
        stale = set(self.collection.get(where={"doc_id": doc_id}, include=[])["ids"]) - set(ids)
        if stale:
            self.collection.delete(ids=sorted(stale))
        log.info("Stored %s: %d chunks (%d stale removed)", filename, len(ids), len(stale))
        return len(ids)

    @_guard("update the chunk")
    def update_chunk(self, chunk_id: str, text: str, embedding: list[float]) -> None:
        """Replace one chunk's text and vector (they must always change together)."""
        if not text.strip():
            raise ValidationError("Chunk text must not be empty.")
        self._check_vector(embedding)
        if not self.collection.get(ids=[chunk_id], include=[])["ids"]:
            raise NotFoundError(f"Chunk '{chunk_id}' not found.")
        self.collection.update(ids=[chunk_id], documents=[text], embeddings=[embedding])
        log.info("Updated chunk %s", chunk_id)

    @_guard("delete the document")
    def delete_document(self, filename: str) -> int:
        """Remove every chunk of `filename`. Returns how many were removed (0 if unknown)."""
        ids = self.collection.get(where={"filename": filename}, include=[])["ids"]
        if ids:
            self.collection.delete(ids=ids)
        log.info("Deleted %s: %d chunks", filename, len(ids))
        return len(ids)

    # ---- document lookups (used to avoid re-indexing) --------------------
    @_guard("look up the document")
    def get_document_info(self, filename: str) -> dict | None:
        """Document-level metadata of an indexed file, or None if it is not indexed."""
        data = self.collection.get(where={"filename": filename}, include=["metadatas"])
        if not data["ids"]:
            return None
        first = min(data["metadatas"], key=lambda m: m.get("chunk_index", 0))
        return {**first, "chunks": len(data["ids"])}

    @_guard("look up the content hash")
    def find_document_by_hash(self, content_hash: str) -> str | None:
        """Filename of an already indexed document with identical content, if any."""
        data = self.collection.get(where={"content_hash": content_hash}, include=["metadatas"],
                                   limit=1)
        return data["metadatas"][0]["filename"] if data["ids"] else None

    # ---- read ------------------------------------------------------------
    @_guard("search")
    def query(self, embedding: list[float], top_k: int,
              filename: str | None = None) -> list[RetrievedChunk]:
        """Return the `top_k` most similar chunks, best first. Optionally restrict to one file."""
        self._check_vector(embedding)
        if top_k < 1:
            raise ValidationError("top_k must be at least 1.")
        total = self.collection.count()
        if total == 0:
            return []
        res = self.collection.query(
            query_embeddings=[embedding],
            n_results=min(top_k, total),
            where={"filename": filename} if filename else None,
            include=["documents", "metadatas", "distances"],
        )
        chunks = []
        for doc, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
            chunks.append(RetrievedChunk(
                text=doc, source=meta.get("filename", "unknown"),
                page=meta.get("page") or None, distance=float(dist),
                chunk_id=meta.get("chunk_id", ""), chunk_index=int(meta.get("chunk_index", 0)),
            ))
        log.info("Vector search returned %d chunk(s) (best distance %s)", len(chunks),
                 f"{chunks[0].distance:.3f}" if chunks else "n/a")
        return chunks

    @_guard("read the document")
    def get_document_chunks(self, filename: str) -> list[dict]:
        data = self.collection.get(where={"filename": filename},
                                   include=["documents", "metadatas"])
        rows = [{"chunk_id": i, "text": d, "page": m.get("page") or None,
                 "chunk_index": m.get("chunk_index", 0)}
                for i, d, m in zip(data["ids"], data["documents"], data["metadatas"])]
        return sorted(rows, key=lambda r: r["chunk_index"])

    def _all_metadatas(self):
        """Yield the metadata of every stored chunk, a page at a time."""
        offset = 0
        while True:
            metas = self.collection.get(include=["metadatas"], limit=1000, offset=offset)["metadatas"] or []
            yield from metas
            if len(metas) < 1000:
                return
            offset += 1000

    @_guard("list documents")
    def list_sources(self) -> list[dict]:
        counts: dict[str, int] = {}
        for m in self._all_metadatas():
            counts[m["filename"]] = counts.get(m["filename"], 0) + 1
        return [{"source": s, "chunks": n} for s, n in sorted(counts.items())]

    @_guard("list documents")
    def list_documents(self) -> list[dict]:
        """One entry per indexed document with its stored metadata (for the admin API)."""
        docs: dict[str, dict] = {}
        for m in self._all_metadatas():
            d = docs.setdefault(m["filename"], {"chunks": 0, "_first": m})
            d["chunks"] += 1
            if m.get("chunk_index", 0) < d["_first"].get("chunk_index", 0):
                d["_first"] = m
        out = []
        for name, d in sorted(docs.items()):
            first = d["_first"]
            out.append({"document_id": first.get("doc_id") or make_doc_id(name), "filename": name,
                        "chunks": d["chunks"], "file_type": first.get("file_type"),
                        "title": first.get("title"), "page_count": first.get("page_count"),
                        "size_bytes": first.get("size_bytes"), "indexed_at": first.get("indexed_at")})
        return out

    @_guard("look up the document id")
    def find_filename_by_doc_id(self, doc_id: str) -> str | None:
        data = self.collection.get(where={"doc_id": doc_id}, include=["metadatas"], limit=1)
        return data["metadatas"][0]["filename"] if data["ids"] else None

    def count(self) -> int:
        return self.collection.count()
