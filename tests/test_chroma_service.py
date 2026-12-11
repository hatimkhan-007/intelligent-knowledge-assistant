"""Task 3: persistent ChromaDB service."""
import pytest

from app.errors import EmbeddingSpaceMismatchError, NotFoundError, ValidationError
from app.services.chroma_service import ChromaService, make_chunk_id, make_doc_id

DIMS = 8


def vec(i: int) -> list[float]:
    v = [0.0] * DIMS
    v[i % DIMS] = 1.0
    return v


def chunks(*texts, page=None):
    return [{"text": t, "page": page} for t in texts]


@pytest.fixture
def store(tmp_path):
    return ChromaService(tmp_path / "db", "kb", DIMS, "model-a")


def test_initialises_persistent_collection_and_survives_restart(tmp_path):
    first = ChromaService(tmp_path / "db", "kb", DIMS, "model-a")
    assert first.count() == 0 and (tmp_path / "db").is_dir()
    first.upsert_document("a.txt", chunks("hello"), [vec(0)])
    second = ChromaService(tmp_path / "db", "kb", DIMS, "model-a")  # simulates a server restart
    assert second.count() == 1


def test_unique_deterministic_ids_and_metadata(store):
    store.upsert_document("a.txt", chunks("one", "two", page=3), [vec(0), vec(1)])
    store.upsert_document("b.txt", chunks("one"), [vec(2)])  # same text, different file
    rows = store.get_document_chunks("a.txt")
    doc_id = make_doc_id("a.txt")
    assert [r["chunk_id"] for r in rows] == [make_chunk_id(doc_id, 0), make_chunk_id(doc_id, 1)]
    assert rows[0]["page"] == 3 and rows[1]["chunk_index"] == 1
    assert make_doc_id("a.txt") != make_doc_id("b.txt") and store.count() == 3
    meta = store.collection.get(ids=[rows[0]["chunk_id"]], include=["metadatas"])["metadatas"][0]
    assert meta == {"filename": "a.txt", "doc_id": doc_id, "page": 3, "chunk_index": 0,
                    "chunk_id": rows[0]["chunk_id"]}


def test_txt_chunks_without_page_store_and_return_none(store):
    store.upsert_document("a.txt", chunks("plain text"), [vec(0)])
    assert store.get_document_chunks("a.txt")[0]["page"] is None
    assert store.query(vec(0), 1)[0].page is None


def test_reingest_updates_in_place_and_removes_stale_chunks(store):
    store.upsert_document("a.txt", chunks("v1 one", "v1 two", "v1 three"), [vec(0), vec(1), vec(2)])
    store.upsert_document("a.txt", chunks("v2 one", "v2 two"), [vec(3), vec(4)])
    rows = store.get_document_chunks("a.txt")
    assert [r["text"] for r in rows] == ["v2 one", "v2 two"] and store.count() == 2


def test_update_single_chunk(store):
    store.upsert_document("a.txt", chunks("old"), [vec(0)])
    cid = store.get_document_chunks("a.txt")[0]["chunk_id"]
    store.update_chunk(cid, "new text", vec(5))
    assert store.get_document_chunks("a.txt")[0]["text"] == "new text"
    assert store.query(vec(5), 1)[0].text == "new text"
    with pytest.raises(NotFoundError):
        store.update_chunk("missing", "x", vec(1))


def test_delete_document(store):
    store.upsert_document("a.txt", chunks("x", "y"), [vec(0), vec(1)])
    store.upsert_document("b.txt", chunks("z"), [vec(2)])
    assert store.delete_document("a.txt") == 2
    assert store.delete_document("a.txt") == 0           # idempotent
    assert [s["source"] for s in store.list_sources()] == ["b.txt"]
    assert store.get_document_chunks("a.txt") == []


def test_semantic_search_orders_by_similarity_and_returns_metadata(store):
    store.upsert_document("a.txt", chunks("alpha", "beta", page=2), [vec(0), vec(1)])
    store.upsert_document("b.txt", chunks("gamma"), [vec(2)])
    hits = store.query(vec(1), top_k=3)
    assert [h.text for h in hits][0] == "beta" and hits[0].distance < 1e-6
    assert hits[0].source == "a.txt" and hits[0].page == 2 and hits[0].chunk_id
    assert hits == sorted(hits, key=lambda h: h.distance)


def test_search_top_k_larger_than_collection_and_file_filter(store):
    store.upsert_document("a.txt", chunks("alpha"), [vec(0)])
    store.upsert_document("b.txt", chunks("beta"), [vec(1)])
    assert len(store.query(vec(0), top_k=50)) == 2
    only_b = store.query(vec(0), top_k=5, filename="b.txt")
    assert [h.source for h in only_b] == ["b.txt"]


def test_search_on_empty_store(store):
    assert store.query(vec(0), 3) == []


def test_dimension_is_enforced_everywhere(store):
    with pytest.raises(ValidationError, match="dimensions"):
        store.upsert_document("a.txt", chunks("x"), [[0.1] * (DIMS + 1)])
    with pytest.raises(ValidationError, match="dimensions"):
        store.query([0.1] * 3, 1)
    with pytest.raises(ValidationError, match="NaN"):
        store.upsert_document("a.txt", chunks("x"), [[float("nan")] * DIMS])
    assert store.count() == 0


def test_input_validation(store):
    with pytest.raises(ValidationError):
        store.upsert_document("a.txt", [], [])
    with pytest.raises(ValidationError):
        store.upsert_document("a.txt", chunks("x", "y"), [vec(0)])
    with pytest.raises(ValidationError):
        store.upsert_document("a.txt", chunks("  "), [vec(0)])
    with pytest.raises(ValidationError):
        store.query(vec(0), 0)


def test_opening_with_other_model_or_dimension_is_refused(tmp_path):
    ChromaService(tmp_path / "db", "kb", DIMS, "model-a")
    with pytest.raises(EmbeddingSpaceMismatchError, match="--reset"):
        ChromaService(tmp_path / "db", "kb", 16, "model-a")
    with pytest.raises(EmbeddingSpaceMismatchError):
        ChromaService(tmp_path / "db", "kb", DIMS, "model-b")


def test_reset_allows_new_embedding_settings(tmp_path):
    s = ChromaService(tmp_path / "db", "kb", DIMS, "model-a")
    s.upsert_document("a.txt", chunks("x"), [vec(0)])
    s.reset()
    assert s.count() == 0
