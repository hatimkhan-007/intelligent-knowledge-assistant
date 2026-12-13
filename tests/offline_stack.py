"""Builds the REAL ingestion + RAG stack on top of the fake Gemini client (no network)."""
from pathlib import Path
from types import SimpleNamespace

from app.ai_models import GenerationSettings
from app.services.chroma_service import ChromaService
from app.services.document_processor import DocumentProcessor
from app.services.embedding_service import EmbeddingService
from app.services.gemini_service import GeminiService
from app.services.ingestion_service import IngestionService
from app.services.rag_pipeline import RagPipeline
from tests.fakes import FakeGenAIClient, extractive_reader

# Calibrated for the bag-of-words stand-in embeddings (real Gemini embeddings need their own
# values: run `python -m scripts.rag_eval` to find them).
OFFLINE_DEFAULTS = dict(chunk_size=300, chunk_overlap=50, top_k=5, max_distance=0.85,
                        relative_margin=0.2)


def build_stack(kb_dir: Path, chroma_dir: Path, reader=extractive_reader, **overrides):
    opt = {**OFFLINE_DEFAULTS, **overrides}
    client = FakeGenAIClient()
    client.models.generate_handler = reader
    embedder = EmbeddingService(client, "gemini-embedding-2", 768, sleep=lambda s: None)
    gemini = GeminiService(client, GenerationSettings("fake-chat", None), sleep=lambda s: None)
    store = ChromaService(chroma_dir, "kb", embedder.dimensions, embedder.model)
    processor = DocumentProcessor(opt["chunk_size"], opt["chunk_overlap"], (".pdf", ".txt"))
    ingestion = IngestionService(processor, embedder, store, kb_dir)
    rag = RagPipeline(gemini, embedder, store, opt["top_k"], opt["max_distance"], 6, "Assistant",
                      "the test knowledge base", relative_margin=opt["relative_margin"])
    return SimpleNamespace(client=client, embedder=embedder, gemini=gemini, store=store,
                           processor=processor, ingestion=ingestion, rag=rag)
