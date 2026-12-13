"""Orchestrates: file -> chunks -> embeddings -> ChromaDB, without redundant work.

Outcome of ingesting one file (IngestResult.status):
    indexed    new document, now searchable
    updated    the file changed (or chunk settings changed): old chunks replaced
    unchanged  identical file already indexed: nothing embedded, no API calls made
    duplicate  new filename but identical content to another indexed document: skipped
"""
import logging
import shutil
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from app.errors import NotFoundError
from app.services.chroma_service import ChromaService
from app.services.document_processor import DocumentProcessor
from app.services.embedding_service import EmbeddingService

log = logging.getLogger(__name__)

INDEXED, UPDATED, UNCHANGED, DUPLICATE = "indexed", "updated", "unchanged", "duplicate"
_INCOMING = ".incoming"


@dataclass
class IngestResult:
    document: str
    status: str
    chunks: int
    duplicate_of: str | None = None
    warnings: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return self.status in (INDEXED, UPDATED)

    def to_dict(self) -> dict:
        d = asdict(self)
        if not d["duplicate_of"]:
            del d["duplicate_of"]
        if not d["warnings"]:
            del d["warnings"]
        return d


class IngestionService:
    def __init__(self, processor: DocumentProcessor, embedder: EmbeddingService,
                 store: ChromaService, knowledge_dir: Path):
        self.processor = processor
        self.embedder = embedder
        self.store = store
        self.knowledge_dir = Path(knowledge_dir)

    # ---- one file -----------------------------------------------------------
    def ingest_file(self, path: Path, force: bool = False) -> IngestResult:
        """Index one file. Nothing is embedded (or written) if it is already indexed as-is."""
        raw = self.processor.load(Path(path))            # validates, reads once, hashes
        name = raw.filename
        existing = self.store.get_document_info(name)

        if existing and not force:
            if (existing.get("content_hash") == raw.content_hash
                    and existing.get("chunk_config") == self.processor.chunk_config):
                log.info("Skipped %s: already indexed and unchanged", name)
                return IngestResult(name, UNCHANGED, existing["chunks"])
        elif not existing and not force:
            twin = self.store.find_document_by_hash(raw.content_hash)
            if twin:
                log.info("Skipped %s: identical content to %s", name, twin)
                return IngestResult(name, DUPLICATE, 0, duplicate_of=twin)

        doc = self.processor.parse(raw)                  # raises DocumentError if unreadable/empty
        embeddings = self.embedder.embed_documents([c["text"] for c in doc.chunks])
        meta = {**doc.metadata(), "chunk_config": self.processor.chunk_config,
                "indexed_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        # The old version is replaced only now, after parsing and embedding succeeded.
        n = self.store.upsert_document(name, doc.chunks, embeddings, meta)
        status = UPDATED if existing else INDEXED
        log.info("%s %s (%d chunks, %d pages)", status.capitalize(), name, n, doc.page_count)
        return IngestResult(name, status, n, warnings=doc.warnings)

    def ingest_upload(self, filename: str, data: bytes) -> IngestResult:
        """Index uploaded bytes; keep the file in the knowledge folder only if it was accepted.

        A failed re-upload therefore never destroys the previously working file.
        """
        incoming = self.knowledge_dir / _INCOMING
        incoming.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=incoming) as tmp:
            staged = Path(tmp) / filename
            staged.write_bytes(data)
            result = self.ingest_file(staged)
            if result.changed:
                shutil.move(str(staged), str(self.knowledge_dir / filename))
        return result

    # ---- whole folder ---------------------------------------------------------
    def ingest_directory(self, prune: bool = True) -> dict:
        """Synchronise the index with the knowledge folder.

        New/changed files are indexed, unchanged ones skipped, and (with prune) documents whose
        file has been removed from the folder are deleted from the index.
        """
        self.knowledge_dir.mkdir(parents=True, exist_ok=True)
        summary: dict = {"indexed": {}, "updated": {}, "unchanged": [], "duplicates": {},
                         "removed": [], "skipped": [], "failed": {}, "warnings": {}}
        present: set[str] = set()
        for path in sorted(self.knowledge_dir.iterdir()):
            if not path.is_file() or path.name.startswith("."):
                continue
            if not self.processor.is_supported(path.name):
                summary["skipped"].append(path.name)
                continue
            present.add(path.name)
            try:
                r = self.ingest_file(path)
            except Exception as e:  # keep going; report per-file failures
                log.warning("Failed to ingest %s: %s", path.name, e)
                summary["failed"][path.name] = getattr(e, "message", str(e))
                continue
            if r.status == INDEXED:
                summary["indexed"][r.document] = r.chunks
            elif r.status == UPDATED:
                summary["updated"][r.document] = r.chunks
            elif r.status == UNCHANGED:
                summary["unchanged"].append(r.document)
            else:
                summary["duplicates"][r.document] = r.duplicate_of
            if r.warnings:
                summary["warnings"][r.document] = r.warnings

        if prune:
            for doc in self.store.list_sources():
                if doc["source"] not in present:
                    self.store.delete_document(doc["source"])
                    summary["removed"].append(doc["source"])
        summary["ingested"] = {**summary["indexed"], **summary["updated"]}  # kept for API clients
        summary["total_chunks"] = self.store.count()
        log.info("Directory sync: %d indexed, %d updated, %d unchanged, %d duplicates, "
                 "%d removed, %d failed", len(summary["indexed"]), len(summary["updated"]),
                 len(summary["unchanged"]), len(summary["duplicates"]), len(summary["removed"]),
                 len(summary["failed"]))
        return summary

    # ---- delete ---------------------------------------------------------------
    def delete_document(self, filename: str) -> None:
        path = self.knowledge_dir / filename
        if self.store.delete_document(filename) == 0 and not path.exists():
            raise NotFoundError(f"Document '{filename}' not found.")
        path.unlink(missing_ok=True)
        log.info("Deleted document %s", filename)
