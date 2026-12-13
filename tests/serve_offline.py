"""Demo backend with NO API key: real Flask API + real RAG pipeline over knowledge_docs/, but with
offline stand-ins for Gemini (see tests/fakes.py). Lets you test your frontend wiring first.

    python -m tests.serve_offline            # http://localhost:5000, admin key: dev-admin-key

Answers are quoted sentences, not fluent Gemini text, and only word-level matching works.
"""
import os
import tempfile
from pathlib import Path

from tests import sdk_stubs

sdk_stubs.install_missing()

from app import create_app  # noqa: E402
from app.config import Config, parse_origins  # noqa: E402
from app.services.container import Services  # noqa: E402
from tests.offline_stack import build_stack  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

if __name__ == "__main__":
    origins = parse_origins(os.getenv("CORS_ORIGINS", "http://localhost:3000,http://localhost:5173"))
    tmp = tempfile.mkdtemp(prefix="offline_demo_")
    docs = Path(tmp) / "knowledge_docs"
    docs.mkdir()
    for f in (ROOT / "knowledge_docs").iterdir():
        if f.is_file():
            (docs / f.name).write_bytes(f.read_bytes())
    st = build_stack(docs, Path(tmp) / "chroma")
    cfg = Config(knowledge_dir=docs, chroma_dir=Path(tmp) / "chroma", admin_api_key="dev-admin-key",
                 cors_origins=origins, auto_ingest_on_start=True, max_distance=0.85, gemini_api_key="offline")
    app = create_app(cfg, services=Services(st.gemini, st.embedder, st.store, st.processor, st.ingestion, st.rag))
    print("=" * 70, "\nOFFLINE DEMO BACKEND - stand-in AI, not Gemini. Admin key: dev-admin-key",
          f"\nAllowed origins: {origins}\n" + "=" * 70)
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", 5000)))
