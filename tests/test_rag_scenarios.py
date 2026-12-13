"""Task 5: end-to-end RAG scenarios through the real pipeline.

Everything runs for real: file parsing, chunking, embedding service, ChromaDB logic, distance
filtering, prompt building, generation call and answer/citation parsing. Only two things are
stand-ins (see tests/fakes.py): the embedding model is a word-hashing function and the LLM is
an extractive reader that can only quote the <context> it is sent.
Consequence: paraphrase tests here vary wording only lexically. Meaning-level paraphrase,
and how well Gemini obeys the refusal rules, are checked live by `python -m scripts.rag_eval`.
"""
import pytest

from tests.corpus import write_corpus
from tests.offline_stack import build_stack
from tests.pdf_builder import make_pdf


@pytest.fixture
def st(tmp_path):
    stack = build_stack(write_corpus(tmp_path / "kb"), tmp_path / "c")
    stack.ingestion.ingest_directory()
    return stack


def sources_of(result):
    return {(s["source"], s["page"]) for s in result.sources}


# ---------------------------------------------------------------- 1. directly answered
@pytest.mark.parametrize("question,expected_text,expected_source", [
    ("When is the support team available?", "Monday to Friday from 9 AM to 5 PM", ("support_policy.txt", None)),
    ("How long does the password reset link last?", "expires after one hour", ("account_guide.txt", None)),
    ("What is the maximum upload size for assignments?", "25 MB", ("handbook.pdf", 2)),
    ("How much does the Pro plan cost per month?", "12 dollars per month", ("billing_policy.txt", None)),
])
def test_direct_questions_are_answered_from_the_right_document_and_page(st, question, expected_text,
                                                                         expected_source):
    r = st.rag.answer(question)
    assert r.used_knowledge_base and expected_text in r.answer
    assert expected_source in sources_of(r)
    assert "[1]" not in r.answer                      # citation markers are removed from the text
    assert all(s["score"] > 0 for s in r.sources)


# ---------------------------------------------------------------- 2. needs several chunks
def test_question_spanning_two_documents(st):
    r = st.rag.answer("When is the support team available and how long does the password reset link last?")
    assert "Monday to Friday" in r.answer and "one hour" in r.answer
    assert {s["source"] for s in r.sources} == {"support_policy.txt", "account_guide.txt"}


def test_question_spanning_two_chunks_of_one_document(st):
    r = st.rag.answer("How long does the license key last and when do backups run?")
    chunk_ids = {c.chunk_id for c in r.retrieval.chunks if c.source == "long_manual.txt"}
    assert len(chunk_ids) >= 2, "facts live in different chunks of the same file"
    assert "twelve months" in r.answer and "02:00" in r.answer
    assert {s["source"] for s in r.sources} == {"long_manual.txt"}


def test_question_spanning_two_pdf_pages_cites_both_pages(st):
    r = st.rag.answer("How many hours are late submissions accepted and what is the appeal deadline "
                      "in days after grade publication?")
    assert "48 hours" in r.answer and "7 days" in r.answer
    assert sources_of(r) == {("handbook.pdf", 2), ("handbook.pdf", 3)}


# ---------------------------------------------------------------- 3. different wording
@pytest.mark.parametrize("question", [
    "What is the refund period in days?",
    "How many days do I have to request a refund?",
    "Within how many days can a refund be requested after payment?",
])
def test_reworded_questions_reach_the_same_fact(st, question):
    r = st.rag.answer(question)
    assert r.used_knowledge_base and "14 days" in r.answer
    assert sources_of(r) == {("billing_policy.txt", None)}


# ---------------------------------------------------------------- 4. unrelated questions
@pytest.mark.parametrize("question", [
    "What is the capital of France?",
    "Who won the cricket world cup?",
    "zzz qqq xxx",
])
def test_unrelated_questions_get_an_honest_answer_and_no_sources(st, question):
    r = st.rag.answer(question)
    assert not r.used_knowledge_base and r.sources == []
    assert "no information" in r.answer.lower() or "couldn't find" in r.answer.lower()
    for name in ("support_policy", "billing_policy", "handbook"):
        assert name not in r.answer                  # does not pretend a document is relevant


def test_near_miss_passes_retrieval_but_is_refused_and_shows_no_sources(st):
    """Shares the word 'support' with a document, so retrieval keeps chunks; the answer step
    must still refuse and must not advertise the document as a source."""
    r = st.rag.answer("Is there support for Mars missions?")
    assert r.retrieval.chunks, "retrieval alone cannot tell this question is off-topic"
    assert not r.used_knowledge_base and r.sources == []


def test_small_talk_is_not_treated_as_a_knowledge_question(st):
    r = st.rag.answer("hello")
    assert "Hello" in r.answer and r.sources == [] and not r.used_knowledge_base


# ---------------------------------------------------------------- 5. empty documents
def test_knowledge_base_made_only_of_empty_documents_answers_honestly(tmp_path):
    kb = tmp_path / "kb"
    kb.mkdir()
    (kb / "empty.txt").write_bytes(b"")
    (kb / "spaces.txt").write_text("   \n  ")
    (kb / "blank.pdf").write_bytes(make_pdf([[], []]))
    st = build_stack(kb, tmp_path / "c")
    summary = st.ingestion.ingest_directory()
    assert set(summary["failed"]) == {"empty.txt", "spaces.txt", "blank.pdf"} and st.store.count() == 0
    r = st.rag.answer("When is the support team available?")
    assert r.retrieval.reason == "empty_index" and not r.used_knowledge_base and r.sources == []


def test_an_empty_file_does_not_break_the_good_ones(st, tmp_path):
    (st.ingestion.knowledge_dir / "empty.txt").write_bytes(b"")
    summary = st.ingestion.ingest_directory()
    assert list(summary["failed"]) == ["empty.txt"] and len(summary["unchanged"]) == 5
    assert st.rag.answer("When is the support team available?").used_knowledge_base


# ---------------------------------------------------------------- 6. missing documents
def test_answer_disappears_when_its_document_is_deleted(st):
    q = "How long does the password reset link last?"
    assert st.rag.answer(q).used_knowledge_base
    st.ingestion.delete_document("account_guide.txt")
    r = st.rag.answer(q)
    assert not r.used_knowledge_base and r.sources == []


def test_answer_disappears_when_file_is_removed_from_the_folder_and_synced(st):
    (st.ingestion.knowledge_dir / "billing_policy.txt").unlink()
    st.ingestion.ingest_directory()
    r = st.rag.answer("What is the refund period in days?")
    assert not r.used_knowledge_base and r.sources == []


def test_document_that_was_never_added_is_not_found(st):
    r = st.rag.answer("What does the employee vacation policy say about parental leave?")
    assert not r.used_knowledge_base and r.sources == []


# ---------------------------------------------------------------- 7. duplicate ingestion
def test_ingesting_everything_twice_changes_nothing_and_returns_no_duplicate_sources(st):
    before = st.store.count()
    q = "When is the support team available?"
    first = st.rag.answer(q)
    st.ingestion.ingest_directory()
    st.ingestion.ingest_directory()
    second = st.rag.answer(q)
    assert st.store.count() == before
    ids = [c.chunk_id for c in second.retrieval.candidates]
    assert len(ids) == len(set(ids)), "a chunk must never appear twice in the results"
    assert first.answer == second.answer and first.sources == second.sources


def test_updated_document_answers_with_new_content_not_old(st):
    kb = st.ingestion.knowledge_dir
    q = "How many days do I have to request a refund?"
    assert "14 days" in st.rag.answer(q).answer
    (kb / "billing_policy.txt").write_text("Billing Policy\n\nYou can request a refund within 30 days "
                                           "of your first payment.")
    st.ingestion.ingest_directory()
    answer = st.rag.answer(q).answer
    assert "30 days" in answer and "14 days" not in answer
