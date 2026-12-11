"""Task 2: embeddings for document chunks and user queries."""
import math

import pytest

from app.errors import ConfigurationError, EmbeddingError, RateLimitError, ValidationError
from app.services.embedding_service import EmbeddingService
from tests.fakes import FakeGenAIClient, api_error

NO_SLEEP = lambda s: None  # noqa: E731


def make(model="gemini-embedding-2", dims=768, **kw):
    client = FakeGenAIClient()
    return EmbeddingService(client, model, dims, sleep=NO_SLEEP, **kw), client.models


def norm(v):
    return math.sqrt(sum(x * x for x in v))


def test_v2_uses_text_prefixes_and_never_sends_task_type():
    svc, m = make("gemini-embedding-2", 768)
    svc.embed_documents(["Refunds take 5 days"])
    svc.embed_query("How long do refunds take?")
    doc_call, query_call = m.embed_calls
    assert doc_call.contents == ["title: none | text: Refunds take 5 days"]
    assert query_call.contents == ["task: search result | query: How long do refunds take?"]
    for call in m.embed_calls:  # gemini-embedding-2 rejects task_type
        assert not hasattr(call.config, "task_type")
        assert call.config.output_dimensionality == 768


def test_001_uses_task_types_and_plain_text():
    svc, m = make("gemini-embedding-001", 768)
    svc.embed_documents(["Refunds take 5 days"])
    svc.embed_query("refund time?")
    doc_call, query_call = m.embed_calls
    assert doc_call.config.task_type == "RETRIEVAL_DOCUMENT"
    assert query_call.config.task_type == "RETRIEVAL_QUERY"
    assert doc_call.contents == ["Refunds take 5 days"]
    assert doc_call.config.output_dimensionality == 768


@pytest.mark.parametrize("model", ["gemini-embedding-2", "gemini-embedding-001"])
def test_vectors_have_configured_dimension_and_unit_length(model):
    svc, _ = make(model, 256)
    vecs = svc.embed_documents(["alpha beta", "gamma delta"])
    q = svc.embed_query("alpha")
    assert all(len(v) == 256 for v in vecs + [q])
    assert all(abs(norm(v) - 1) < 1e-6 for v in vecs + [q])  # fake returns length 3 -> normalised


def test_batches_large_inputs():
    svc, m = make(batch_size=50)
    vecs = svc.embed_documents([f"chunk number {i}" for i in range(120)])
    assert len(vecs) == 120 and [len(c.contents) for c in m.embed_calls] == [50, 50, 20]


def test_empty_list_makes_no_call():
    svc, m = make()
    assert svc.embed_documents([]) == [] and m.embed_calls == []


def test_empty_text_rejected_before_calling_api():
    svc, m = make()
    for bad in ("", "   ", None):
        with pytest.raises(ValidationError):
            svc.embed_query(bad)
    with pytest.raises(ValidationError):
        svc.embed_documents(["ok", " "])
    assert m.embed_calls == []


def test_wrong_dimension_from_api_is_an_error():
    svc, m = make(dims=768)
    m.wrong_dims = 3072
    with pytest.raises(EmbeddingError, match="size mismatch"):
        svc.embed_query("hi")


def test_merged_batch_falls_back_to_one_request_per_text():
    svc, m = make()
    m.embed_returns_single_vector = True
    assert len(svc.embed_documents(["one two", "three four", "five six"])) == 3
    assert len(m.embed_calls) == 1 + 3  # the failed batch, then one call each


def test_transient_failure_retried_and_rate_limit_mapped():
    svc, m = make(max_retries=1)
    m.embed_script = [api_error(503), None]
    assert len(svc.embed_query("hello")) == 768

    m.embed_script = [api_error(429), api_error(429)]
    with pytest.raises(RateLimitError):
        svc.embed_query("hello")


def test_configuration_is_validated_up_front():
    client = FakeGenAIClient()
    with pytest.raises(ConfigurationError, match="Unsupported embedding model"):
        EmbeddingService(client, "text-embedding-004", 768)
    for dims in (64, 5000):
        with pytest.raises(ConfigurationError, match="outside the supported range"):
            EmbeddingService(client, "gemini-embedding-2", dims)


def test_similar_texts_are_closer_than_unrelated_ones():
    svc, _ = make(dims=256)
    doc_a, doc_b = svc.embed_documents(["password reset email link", "office opening hours monday"])
    q = svc.embed_query("how do I reset my password")
    dot = lambda a, b: sum(x * y for x, y in zip(a, b))  # noqa: E731
    assert dot(q, doc_a) > dot(q, doc_b)
