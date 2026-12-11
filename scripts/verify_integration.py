"""End-to-end check of Gemini + embeddings + ChromaDB.

Usage (needs a real GEMINI_API_KEY in .env, uses a throw-away temp database):
    python -m scripts.verify_integration

The same six checks run offline in tests/test_integration.py against test doubles.
"""
import math
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

DOCS = {
    "password_help.txt": "To reset your password, open the login page and click 'Forgot password'. "
                         "A reset link is emailed to you and expires after one hour.",
    "office_hours.txt": "Our support team is available Monday to Friday from 9 AM to 5 PM.",
    "refund_policy.txt": "Refunds are issued to the original payment method within five business days.",
}
QUESTION = "How do I reset my forgotten password?"


@dataclass
class Check:
    name: str
    ok: bool
    detail: str


def run_checks(gemini, embedder, store) -> list[Check]:
    """Run the six integration checks. Never raises: failures are reported per check."""
    results: list[Check] = []

    def check(name, fn):
        try:
            results.append(Check(name, True, fn() or ""))
        except Exception as e:  # report and carry on
            results.append(Check(name, False, f"{type(e).__name__}: {getattr(e, 'message', e)}"))

    def gemini_connection():
        reply = gemini.ping()
        assert reply.strip(), "empty reply"
        return f"model replied {reply.strip()[:30]!r}"

    def embedding_generation():
        docs = embedder.embed_documents(list(DOCS.values()))
        query = embedder.embed_query(QUESTION)
        assert len(docs) == len(DOCS)
        for vec in docs + [query]:
            assert len(vec) == embedder.dimensions, f"dimension {len(vec)} != {embedder.dimensions}"
            assert abs(math.sqrt(sum(v * v for v in vec)) - 1) < 1e-3, "vector is not unit length"
        return f"{len(docs)} document vectors + 1 query vector, {embedder.dimensions} dims, unit length"

    def chroma_initialisation():
        assert store.count() == 0, f"expected an empty collection, found {store.count()} chunks"
        return f"collection ready at {store.persist_dir}"

    def document_insertion():
        for name, text in DOCS.items():
            store.upsert_document(name, [{"text": text, "page": None}], embedder.embed_documents([text]))
        assert store.count() == len(DOCS), f"expected {len(DOCS)} chunks, found {store.count()}"
        sources = {s["source"] for s in store.list_sources()}
        assert sources == set(DOCS), f"unexpected sources {sources}"
        return f"{store.count()} chunks stored"

    def semantic_search():
        hits = store.query(embedder.embed_query(QUESTION), top_k=3)
        assert hits, "no results"
        assert hits[0].source == "password_help.txt", \
            f"top hit was {hits[0].source} (distance {hits[0].distance:.3f})"
        order = " > ".join(f"{h.source}({h.distance:.2f})" for h in hits)
        return f"ranking: {order}"

    def document_deletion():
        removed = store.delete_document("password_help.txt")
        assert removed == 1, f"removed {removed} chunks"
        assert store.count() == len(DOCS) - 1
        hits = store.query(embedder.embed_query(QUESTION), top_k=3)
        assert all(h.source != "password_help.txt" for h in hits), "deleted document still returned"
        return "deleted document no longer searchable"

    check("1. Gemini connection", gemini_connection)
    check("2. Embedding generation", embedding_generation)
    check("3. ChromaDB initialisation", chroma_initialisation)
    check("4. Document insertion", document_insertion)
    check("5. Semantic search", semantic_search)
    check("6. Document deletion", document_deletion)
    return results


def print_report(results: list[Check]) -> bool:
    for r in results:
        print(f"[{'PASS' if r.ok else 'FAIL'}] {r.name}: {r.detail}")
    ok = all(r.ok for r in results)
    print("\nAll checks passed." if ok else "\nSome checks FAILED.")
    return ok


def main() -> int:
    from app.config import Config
    from app.services.container import build_services
    from app.utils.logging_setup import setup_logging

    cfg = Config()
    setup_logging("WARNING")
    cfg.validate()
    with tempfile.TemporaryDirectory() as tmp:
        # Same services as production, but a temporary database so real data is untouched.
        from dataclasses import replace
        svc = build_services(replace(cfg, chroma_dir=Path(tmp) / "chroma",
                                     chroma_collection="verify_integration"))
        print(f"Chat model: {cfg.chat_model} | Embedding model: {cfg.embedding_model} "
              f"({cfg.embedding_dimensions} dims)\n")
        return 0 if print_report(run_checks(svc.gemini, svc.embedder, svc.store)) else 1


if __name__ == "__main__":
    sys.exit(main())
