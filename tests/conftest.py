import hashlib
import math

import pytest

# Must run before any `app` import: substitutes third-party packages that are not installed.
from tests import sdk_stubs

STUBBED = sdk_stubs.install_missing()

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.services.chroma_service import ChromaService  # noqa: E402
from app.services.container import Services  # noqa: E402
from app.services.document_processor import DocumentProcessor  # noqa: E402
from app.services.ingestion_service import IngestionService  # noqa: E402
from app.services.rag_pipeline import RagPipeline  # noqa: E402


def pytest_report_header(config):
    if STUBBED:
        return f"NOTE: real packages missing, using test stand-ins for: {', '.join(STUBBED)}"


def pytest_configure(config):
    config.addinivalue_line("markers", "live: calls the real Gemini API (needs GEMINI_API_KEY)")


class FakeEmbedder:
    """Deterministic bag-of-words hashing embedder: similar text -> similar vectors."""
    dimensions = 64
    model = "fake-embedder"

    def _vec(self, text):
        v = [0.0] * self.dimensions
        for w in text.lower().split():
            v[int(hashlib.md5(w.strip('.,?!"').encode()).hexdigest(), 16) % self.dimensions] += 1
        n = math.sqrt(sum(x * x for x in v)) or 1
        return [x / n for x in v]

    def embed_documents(self, texts):
        return [self._vec(t) for t in texts]

    def embed_query(self, text):
        return self._vec(text)


class FakeGemini:
    def __init__(self):
        self.last_system = None
        self.last_contents = None

    def generate(self, contents, system_instruction=None, **kw):
        self.last_system, self.last_contents = system_instruction, contents
        return "fake answer"


def build_env(tmp_path, **cfg_overrides):
    """App + fake services. `cfg_overrides` replace Config fields (rate limits, upload size...)."""
    settings = dict(
        chroma_dir=tmp_path / "chroma", knowledge_dir=tmp_path / "kb",
        admin_api_key="secret", cors_origins=["http://localhost:3000"],
        max_distance=0.9, top_k=3, auto_ingest_on_start=False,
        rate_limit_chat=0, rate_limit_admin=0,        # limits are tested explicitly
    )
    cfg = Config(**{**settings, **cfg_overrides})
    embedder, gemini = FakeEmbedder(), FakeGemini()
    store = ChromaService(cfg.chroma_dir, "test", embedder.dimensions, embedder.model)
    proc = DocumentProcessor(cfg.chunk_size, cfg.chunk_overlap, cfg.allowed_extensions,
                             cfg.max_upload_mb * 1024 * 1024)
    ing = IngestionService(proc, embedder, store, cfg.knowledge_dir)
    rag = RagPipeline(gemini, embedder, store, cfg.top_k, cfg.max_distance, 6, "Bot", "tests",
                      rewrite_queries=False)  # FakeGemini cannot rewrite queries
    services = Services(gemini, embedder, store, proc, ing, rag)
    app = create_app(cfg, services=services)
    return app, services, gemini


@pytest.fixture
def env(tmp_path):
    return build_env(tmp_path)


@pytest.fixture
def client(env):
    return env[0].test_client()
