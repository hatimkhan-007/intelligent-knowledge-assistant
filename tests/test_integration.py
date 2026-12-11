"""Gemini service + embedding service + ChromaDB working together (offline, fake Gemini client).

`run_checks` is the same function `python -m scripts.verify_integration` runs live.
"""
import os

import pytest

from app.ai_models import GenerationSettings
from app.services.chroma_service import ChromaService
from app.services.document_processor import DocumentProcessor
from app.services.embedding_service import EmbeddingService
from app.services.gemini_service import GeminiService
from app.services.ingestion_service import IngestionService
from app.services.rag_pipeline import RagPipeline
from scripts.verify_integration import run_checks
from tests.conftest import STUBBED
from tests.fakes import FakeGenAIClient, reply

NO_SLEEP = lambda s: None  # noqa: E731


@pytest.fixture
def stack(tmp_path):
    client = FakeGenAIClient()
    embedder = EmbeddingService(client, "gemini-embedding-2", 768, sleep=NO_SLEEP)
    gemini = GeminiService(client, GenerationSettings("m", "fb"), sleep=NO_SLEEP)
    store = ChromaService(tmp_path / "db", "kb", embedder.dimensions, embedder.model)
    return client, gemini, embedder, store


def test_all_six_checks_pass(stack):
    client, gemini, embedder, store = stack
    client.models.generate_script = [reply("OK")]
    results = run_checks(gemini, embedder, store)
    assert [r.name[0] for r in results] == list("123456")
    assert all(r.ok for r in results), [r for r in results if not r.ok]


def test_checks_report_failures_instead_of_raising(stack):
    client, gemini, embedder, store = stack
    client.models.generate_script = [reply("")]  # Gemini returns nothing
    results = run_checks(gemini, embedder, store)
    assert not results[0].ok and "empty" in results[0].detail.lower()
    assert all(r.ok for r in results[1:])  # the other checks are independent


def test_full_rag_flow_ingest_ask_delete(stack, tmp_path):
    client, gemini, embedder, store = stack
    kb = tmp_path / "kb"
    kb.mkdir()
    (kb / "faq.txt").write_text("Support is open Monday to Friday from 9 AM to 5 PM.")
    (kb / "cats.txt").write_text("Cats sleep for most of the day and enjoy sunny windows.")
    ingestion = IngestionService(DocumentProcessor(1000, 150, (".txt",)), embedder, store, kb)
    assert ingestion.ingest_directory()["total_chunks"] == 2

    rag = RagPipeline(gemini, embedder, store, top_k=2, max_distance=2.0, max_history_turns=6,
                      assistant_name="Bot", assistant_scope="tests")
    client.models.generate_script = [reply("Open weekdays 9 to 5.")]
    result = rag.answer("When is support open Monday to Friday?")
    assert result.answer == "Open weekdays 9 to 5." and result.used_knowledge_base
    assert result.sources[0]["source"] == "faq.txt"
    assert "Monday to Friday" in client.models.generate_calls[-1].config.system_instruction

    ingestion.delete_document("faq.txt")
    assert [s["source"] for s in store.list_sources()] == ["cats.txt"]


def test_model_switch_is_detected_not_silently_mixed(tmp_path):
    from app.errors import EmbeddingSpaceMismatchError
    ChromaService(tmp_path / "db", "kb", 768, "gemini-embedding-001")
    with pytest.raises(EmbeddingSpaceMismatchError):
        ChromaService(tmp_path / "db", "kb", 768, "gemini-embedding-2")


@pytest.mark.live
@pytest.mark.skipif(STUBBED or not os.getenv("GEMINI_API_KEY"),
                    reason="needs the real SDKs installed and GEMINI_API_KEY set")
def test_live_against_real_gemini_and_chroma(tmp_path):
    from dataclasses import replace

    from app.config import Config
    from app.services.container import build_services
    from scripts.verify_integration import print_report

    cfg = replace(Config(), chroma_dir=tmp_path / "chroma", chroma_collection="live_test")
    svc = build_services(cfg)
    assert print_report(run_checks(svc.gemini, svc.embedder, svc.store))
