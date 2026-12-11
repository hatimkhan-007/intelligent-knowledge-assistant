"""Orchestrates: file -> chunks -> embeddings -> ChromaDB."""
import logging
from pathlib import Path

from app.errors import NotFoundError
from app.services.chroma_service import ChromaService
from app.services.document_processor import DocumentProcessor
from app.services.embedding_service import EmbeddingService

log = logging.getLogger(__name__)


class IngestionService:
    def __init__(self, processor: DocumentProcessor, embedder: EmbeddingService,
                 store: ChromaService, knowledge_dir: Path):
        self.processor = processor
        self.embedder = embedder
        self.store = store
        self.knowledge_dir = knowledge_dir

    def ingest_file(self, path: Path) -> int:
        chunks = self.processor.process(path)
        embeddings = self.embedder.embed_documents([c["text"] for c in chunks])
        n = self.store.upsert_document(path.name, chunks, embeddings)
        log.info("Ingested %s (%d chunks)", path.name, n)
        return n

    def ingest_directory(self) -> dict:
        self.knowledge_dir.mkdir(parents=True, exist_ok=True)
        results, failed = {}, {}
        for path in sorted(self.knowledge_dir.iterdir()):
            if not path.is_file() or not self.processor.is_supported(path.name):
                continue
            try:
                results[path.name] = self.ingest_file(path)
            except Exception as e:  # keep going; report per-file failures
                log.warning("Failed to ingest %s: %s", path.name, e)
                failed[path.name] = getattr(e, "message", str(e))
        return {"ingested": results, "failed": failed, "total_chunks": self.store.count()}

    def delete_document(self, filename: str) -> None:
        path = self.knowledge_dir / filename
        known = {d["source"] for d in self.store.list_sources()}
        if filename not in known and not path.exists():
            raise NotFoundError(f"Document '{filename}' not found.")
        self.store.delete_document(filename)
        path.unlink(missing_ok=True)
