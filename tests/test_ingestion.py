"""Task 2: ingestion - chunks, embeddings, ChromaDB, metadata, dedupe, update, delete."""
import pytest

from app.errors import DocumentError, NotFoundError
from tests.corpus import write_corpus
from tests.offline_stack import build_stack
from tests.pdf_builder import make_pdf


@pytest.fixture
def stack(tmp_path):
    kb = tmp_path / "knowledge_docs"
    write_corpus(kb)
    return build_stack(kb, tmp_path / "chroma"), kb


def embed_calls(st):
    return len(st.client.models.embed_calls)


def test_directory_ingest_indexes_pdf_and_txt_with_metadata(stack):
    st, kb = stack
    summary = st.ingestion.ingest_directory()
    assert set(summary["indexed"]) == {"support_policy.txt", "account_guide.txt", "billing_policy.txt",
                                       "long_manual.txt", "handbook.pdf"}
    assert summary["failed"] == {} and summary["total_chunks"] == st.store.count() > 5
    pdf_rows = st.store.get_document_chunks("handbook.pdf")
    assert {r["page"] for r in pdf_rows} == {1, 2, 3}                       # page metadata preserved
    meta = st.store.get_document_info("handbook.pdf")
    assert meta["file_type"] == "pdf" and meta["page_count"] == 3 and len(meta["content_hash"]) == 64
    assert meta["chunk_config"] == "300/50" and meta["indexed_at"].endswith("+00:00")
    txt = st.store.get_document_info("support_policy.txt")
    assert txt["title"] == "Support Policy" and txt["file_type"] == "txt"
    assert st.store.get_document_chunks("support_policy.txt")[0]["page"] is None


def test_duplicate_ingestion_is_skipped_without_calling_the_embedding_api(stack):
    st, kb = stack
    st.ingestion.ingest_directory()
    calls, chunks = embed_calls(st), st.store.count()
    again = st.ingestion.ingest_directory()
    assert again["indexed"] == {} and again["updated"] == {}
    assert len(again["unchanged"]) == 5
    assert embed_calls(st) == calls and st.store.count() == chunks          # nothing re-embedded
    assert st.ingestion.ingest_file(kb / "support_policy.txt").status == "unchanged"


def test_same_content_under_a_new_name_is_a_duplicate(stack):
    st, kb = stack
    st.ingestion.ingest_directory()
    (kb / "support_copy.txt").write_bytes((kb / "support_policy.txt").read_bytes())
    calls = embed_calls(st)
    r = st.ingestion.ingest_file(kb / "support_copy.txt")
    assert (r.status, r.duplicate_of, r.chunks) == ("duplicate", "support_policy.txt", 0)
    assert embed_calls(st) == calls and st.store.get_document_info("support_copy.txt") is None
    summary = st.ingestion.ingest_directory()
    assert summary["duplicates"] == {"support_copy.txt": "support_policy.txt"}


def test_changed_file_is_updated_and_stale_chunks_removed(stack):
    st, kb = stack
    st.ingestion.ingest_directory()
    before = {r["text"] for r in st.store.get_document_chunks("long_manual.txt")}
    (kb / "long_manual.txt").write_text("Installation. Totally new short manual about printers.")
    r = st.ingestion.ingest_file(kb / "long_manual.txt")
    rows = st.store.get_document_chunks("long_manual.txt")
    assert r.status == "updated" and len(rows) == 1 and rows[0]["text"] not in before
    assert "Licensing" not in " ".join(x["text"] for x in rows)


def test_changing_chunk_settings_triggers_reindex(tmp_path):
    kb = write_corpus(tmp_path / "kb")
    first = build_stack(kb, tmp_path / "c", chunk_size=300)
    first.ingestion.ingest_directory()
    second = build_stack(kb, tmp_path / "c", chunk_size=600, chunk_overlap=60)  # same database
    summary = second.ingestion.ingest_directory()
    assert "long_manual.txt" in summary["updated"] and summary["unchanged"] == []


def test_failed_update_keeps_the_previous_version_searchable(stack):
    st, kb = stack
    st.ingestion.ingest_directory()
    (kb / "billing_policy.txt").write_bytes(b"")           # file is now empty
    summary = st.ingestion.ingest_directory()
    assert "is empty" in summary["failed"]["billing_policy.txt"]
    assert st.store.get_document_info("billing_policy.txt") is not None
    assert st.rag.answer("What is the refund period in days?").used_knowledge_base


def test_delete_removes_chunks_and_file(stack):
    st, kb = stack
    st.ingestion.ingest_directory()
    st.ingestion.delete_document("billing_policy.txt")
    assert st.store.get_document_info("billing_policy.txt") is None
    assert not (kb / "billing_policy.txt").exists()
    with pytest.raises(NotFoundError):
        st.ingestion.delete_document("billing_policy.txt")


def test_directory_sync_prunes_documents_whose_file_disappeared(stack):
    st, kb = stack
    st.ingestion.ingest_directory()
    (kb / "billing_policy.txt").unlink()
    assert st.ingestion.ingest_directory()["removed"] == ["billing_policy.txt"]
    assert st.store.get_document_info("billing_policy.txt") is None
    (kb / "account_guide.txt").unlink()
    assert st.ingestion.ingest_directory(prune=False)["removed"] == []      # prune can be disabled


def test_missing_empty_and_unreadable_documents(stack):
    st, kb = stack
    (kb / "empty.txt").write_bytes(b"")
    (kb / "blank.pdf").write_bytes(make_pdf([[]]))
    (kb / "corrupt.pdf").write_bytes(b"not a pdf")
    (kb / "notes.docx").write_bytes(b"PK")
    (kb / ".hidden.txt").write_text("hidden file is ignored")
    summary = st.ingestion.ingest_directory()
    assert set(summary["failed"]) == {"empty.txt", "blank.pdf", "corrupt.pdf"}
    assert summary["skipped"] == ["notes.docx"]
    assert len(summary["indexed"]) == 5                       # good files unaffected by bad ones
    with pytest.raises(NotFoundError):
        st.ingestion.ingest_file(kb / "ghost.txt")
    with pytest.raises(DocumentError):
        st.ingestion.ingest_file(kb / "empty.txt")


def test_empty_knowledge_folder(tmp_path):
    st = build_stack(tmp_path / "nothing_here", tmp_path / "c")
    summary = st.ingestion.ingest_directory()
    assert summary["total_chunks"] == 0 and summary["indexed"] == {} and (tmp_path / "nothing_here").is_dir()


def test_upload_saves_file_only_when_accepted(stack):
    st, kb = stack
    ok = st.ingestion.ingest_upload("new.txt", b"The cafeteria opens at eight in the morning.")
    assert ok.status == "indexed" and (kb / "new.txt").read_text().startswith("The cafeteria")
    with pytest.raises(DocumentError):
        st.ingestion.ingest_upload("bad.txt", b"   ")
    assert not (kb / "bad.txt").exists()
    # a rejected re-upload must not destroy the good version already on disk and in the index
    with pytest.raises(DocumentError):
        st.ingestion.ingest_upload("new.txt", b"\x00\x01\x02" * 50)
    assert (kb / "new.txt").read_text().startswith("The cafeteria")
    assert st.store.get_document_info("new.txt") is not None
    assert [p.name for p in (kb / ".incoming").iterdir()] == []            # staging area cleaned
    assert st.ingestion.ingest_upload("new.txt", b"The cafeteria opens at eight in the morning.").status == "unchanged"
