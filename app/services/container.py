"""Builds all services once and wires their dependencies (simple dependency injection)."""
from dataclasses import dataclass

from app.ai_models import GenerationSettings
from app.config import Config
from app.services.chroma_service import ChromaService
from app.services.document_processor import DocumentProcessor
from app.services.embedding_service import EmbeddingService
from app.services.gemini_client import build_client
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
    client = build_client(cfg.gemini_api_key, cfg.gemini_timeout_s)
    gemini = GeminiService(client, GenerationSettings(
        model=cfg.chat_model, fallback_model=cfg.fallback_chat_model or None,
        temperature=cfg.chat_temperature, max_output_tokens=cfg.chat_max_output_tokens,
        timeout_s=cfg.gemini_timeout_s, max_retries=cfg.gemini_max_retries))
    embedder = EmbeddingService(client, cfg.embedding_model, cfg.embedding_dimensions,
                                cfg.embedding_batch_size, cfg.gemini_max_retries)
    # The store is told the embedder's model/dimension so the two can never drift apart.
    store = ChromaService(cfg.chroma_dir, cfg.chroma_collection,
                          embedder.dimensions, embedder.model)
    processor = DocumentProcessor(cfg.chunk_size, cfg.chunk_overlap, cfg.allowed_extensions,
                                  cfg.max_upload_mb * 1024 * 1024)
    ingestion = IngestionService(processor, embedder, store, cfg.knowledge_dir)
    rag = RagPipeline(gemini, embedder, store, cfg.top_k, cfg.max_distance,
                      cfg.max_history_turns, cfg.assistant_name, cfg.assistant_scope,
                      relative_margin=cfg.relative_margin, max_context_chars=cfg.max_context_chars,
                      temperature=cfg.rag_temperature, rewrite_queries=cfg.query_rewrite)
    return Services(gemini, embedder, store, processor, ingestion, rag)
