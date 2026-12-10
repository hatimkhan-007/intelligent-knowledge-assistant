"""Builds all services once and wires their dependencies (simple dependency injection)."""
from dataclasses import dataclass

from app.config import Config
from app.services import gemini_service
from app.services.chroma_service import ChromaService
from app.services.document_processor import DocumentProcessor
from app.services.embedding_service import EmbeddingService
from app.services.gemini_service import GeminiService
from app.services.ingestion_service import IngestionService
from app.services.rag_pipeline import RagPipeline


@dataclass
class Services:
    gemini: GeminiService
    embedder: EmbeddingService
    store: ChromaService
    processor: DocumentProcessor
    ingestion: IngestionService
    rag: RagPipeline


def build_services(cfg: Config) -> Services:
    client = gemini_service.build_client(cfg.gemini_api_key)
    gemini = GeminiService(client, cfg.chat_model)
    embedder = EmbeddingService(client, cfg.embedding_model, cfg.embedding_dimensions)
    store = ChromaService(cfg.chroma_dir, cfg.chroma_collection)
    processor = DocumentProcessor(cfg.chunk_size, cfg.chunk_overlap, cfg.allowed_extensions)
    ingestion = IngestionService(processor, embedder, store, cfg.knowledge_dir)
    rag = RagPipeline(gemini, embedder, store, cfg.top_k, cfg.max_distance,
                      cfg.max_history_turns, cfg.assistant_name, cfg.assistant_scope)
    return Services(gemini, embedder, store, processor, ingestion, rag)
