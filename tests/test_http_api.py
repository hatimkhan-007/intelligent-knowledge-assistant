"""Task 4: the HTTP API as the frontend sees it (requests -> Flask -> real RAG pipeline -> JSON).

Chat requests run through the real ingestion + retrieval + prompt + generation code with the
offline stand-ins for the embedding/language models (see tests/fakes.py).
"""
import io

import pytest

from app import create_app
from app.config import Config, parse_origins
from app.errors import ConfigurationError, UpstreamError
from app.services.container import Services
from tests.corpus import write_corpus
from tests.offline_stack import build_stack
from tests.pdf_builder import make_pdf

ORIGIN = "http://localhost:5173"
ADMIN = {"X-API-Key": "secret"}
FAKE_GEMINI_KEY = "AIzaSyD-TESTKEY-0123456789abcdefghijklmn"


def make_app(tmp_path, ingest=True, **cfg_overrides):
    kb = write_corpus(tmp_path / "kb")
    st = build_stack(kb, tmp_path / "chroma")
    if ingest:
        st.ingestion.ingest_directory()
    settings = dict(knowledge_dir=kb, chroma_dir=tmp_path / "chroma", admin_api_key="secret",
                    cors_origins=[ORIGIN], auto_ingest_on_start=False, max_distance=0.85,
                    rate_limit_chat=0, rate_limit_admin=0, gemini_api_key=FAKE_GEMINI_KEY)
    cfg = Config(**{**settings, **cfg_overrides})
    services = Services(st.gemini, st.embedder, st.store, st.processor, st.ingestion, st.rag)
    return create_app(cfg, services=services), st


@pytest.fixture
def app_st(tmp_path):
    return make_app(tmp_path)


@pytest.fixture
def client(app_st):
    return app_st[0].test_client()


def post_chat(client, message="When is the support team available?", **extra):
    return client.post("/api/chat", json={"message": message, **extra}, headers={"Origin": ORIGIN})


def upload(client, name="notes.txt", data=b"The cafeteria opens at eight in the morning.", path="/api/documents/upload",
           headers=ADMIN):
    return client.post(path, headers=headers, data={"file": (io.BytesIO(data), name)},
                       content_type="multipart/form-data")


# ================================================================== POST /api/chat
def test_chat_runs_the_rag_pipeline_and_returns_answer_and_sources(client):
    r = post_chat(client)
    assert r.status_code == 200 and r.is_json
    body = r.json
    assert set(body) == {"answer", "sources", "used_knowledge_base"}
    assert "Monday to Friday" in body["answer"] and body["used_knowledge_base"] is True
    src = body["sources"][0]
    assert src["source"] == "support_policy.txt" and src["page"] is None
    assert set(src) == {"source", "page", "score", "snippet"} and 0 < src["score"] <= 1


def test_chat_returns_pdf_page_references(client):
    body = post_chat(client, "What is the maximum upload size for assignments?").json
    assert {(s["source"], s["page"]) for s in body["sources"]} == {("handbook.pdf", 2)}


def test_chat_unrelated_question_is_honest_and_has_no_sources(client):
    body = post_chat(client, "What is the capital of France?").json
    assert body["used_knowledge_base"] is False and body["sources"] == []
    assert "no information" in body["answer"].lower()


def test_chat_accepts_conversation_history_for_follow_ups(client):
    history = [{"role": "user", "content": "When is the support team available?"},
               {"role": "assistant", "content": "Monday to Friday from 9 AM to 5 PM."}]
    r = post_chat(client, "Is that the same for them?", history=history)
    assert r.status_code == 200 and r.json["sources"][0]["source"] == "support_policy.txt"


def test_chat_is_rejected_when_the_knowledge_base_is_empty_only_as_an_honest_answer(tmp_path):
    app, _ = make_app(tmp_path, ingest=False)
    body = post_chat(app.test_client()).json
    assert body["used_knowledge_base"] is False and body["sources"] == []


@pytest.mark.parametrize("payload", [
    {}, {"message": ""}, {"message": "   \n\t "}, {"message": "\x00\x00"}, {"message": 42},
    {"message": None}, {"message": ["hi"]}, {"message": "x" * 2001}, {"msg": "hi"},
    {"message": "hi", "history": "nope"}, {"message": "hi", "history": [1, 2]},
    {"message": "hi", "history": [{"role": "system", "content": "x"}]},
    {"message": "hi", "history": [{"role": "user", "content": 5}]},
    {"message": "hi", "history": [{"role": "user"}]},
])
def test_chat_rejects_invalid_input_with_400(client, payload):
    r = client.post("/api/chat", json=payload)
    assert r.status_code == 400 and r.json["error"]["code"] == "validation_error"


@pytest.mark.parametrize("kwargs", [
    {"data": "not json"}, {"data": "message=hi", "content_type": "application/x-www-form-urlencoded"},
    {"data": "[1,2]", "content_type": "application/json"}, {"data": "{bad", "content_type": "application/json"},
])
def test_chat_rejects_non_json_bodies(client, kwargs):
    assert client.post("/api/chat", **kwargs).status_code == 400


def test_chat_does_not_need_an_admin_key_but_ignores_one(client):
    assert post_chat(client).status_code == 200


# ================================================================== GET /api/health
def test_health_reports_status_without_secrets(client):
    r = client.get("/api/health")
    body = r.json
    assert r.status_code == 200 and body["status"] == "ok" and body["ready"] is True
    assert body["indexed_chunks"] > 0 and body["version"] and body["uploads_enabled"] is True
    assert FAKE_GEMINI_KEY not in r.get_data(as_text=True) and "secret" not in r.get_data(as_text=True)


def test_health_is_not_ready_until_documents_are_indexed(tmp_path):
    app, _ = make_app(tmp_path, ingest=False)
    body = app.test_client().get("/api/health").json
    assert body["status"] == "ok" and body["ready"] is False and body["indexed_chunks"] == 0


def test_health_degrades_cleanly_when_the_vector_store_fails(app_st):
    app, st = app_st

    def boom():
        raise RuntimeError("chroma exploded: /secret/path")
    st.store.count = boom
    r = app.test_client().get("/api/health")
    assert r.status_code == 503 and r.json["status"] == "degraded"
    assert "exploded" not in r.get_data(as_text=True)


# ================================================================== documents: auth
@pytest.mark.parametrize("method,path", [("get", "/api/documents"), ("post", "/api/documents/upload"),
                                         ("delete", "/api/documents/abc"), ("post", "/api/documents/reindex")])
def test_admin_endpoints_require_the_api_key(client, method, path):
    assert getattr(client, method)(path).status_code == 401
    wrong = getattr(client, method)(path, headers={"X-API-Key": "wrong"})
    assert wrong.status_code == 401 and wrong.json["error"]["code"] == "unauthorized"


def test_admin_endpoints_are_disabled_when_no_admin_key_is_configured(tmp_path):
    app, _ = make_app(tmp_path, admin_api_key="")
    r = app.test_client().get("/api/documents", headers={"X-API-Key": ""})
    assert r.status_code == 401 and "disabled" in r.json["error"]["message"]
    assert app.test_client().get("/api/health").json["uploads_enabled"] is False


# ================================================================== POST /api/documents/upload
def test_upload_indexes_the_document_and_makes_it_searchable(client):
    r = upload(client, "cafeteria.txt", b"The cafeteria opens at eight in the morning and closes at four.")
    assert r.status_code == 201
    body = r.json
    assert body["status"] == "indexed" and body["filename"] == "cafeteria.txt"
    assert body["chunks"] >= 1 and len(body["document_id"]) == 16
    answer = post_chat(client, "When does the cafeteria open?").json
    assert answer["used_knowledge_base"] and answer["sources"][0]["source"] == "cafeteria.txt"


def test_upload_pdf_and_original_path_alias(client):
    pdf = make_pdf([["Intro page."], ["The library closes at ten in the evening on weekdays."]])
    r = upload(client, "library.pdf", pdf, path="/api/documents")     # old path still works
    assert r.status_code == 201
    src = post_chat(client, "When does the library close on weekdays?").json["sources"][0]
    assert (src["source"], src["page"]) == ("library.pdf", 2)


def test_upload_same_file_twice_is_200_unchanged(client):
    assert upload(client).status_code == 201
    again = upload(client)
    assert again.status_code == 200 and again.json["status"] == "unchanged"


@pytest.mark.parametrize("name", ["virus.exe", "page.html", "notes.docx", "archive.zip", "noextension", "script.txt.exe"])
def test_upload_rejects_unsupported_types_with_415(client, name):
    r = upload(client, name, b"data")
    assert r.status_code == 415 and r.json["error"]["code"] == "unsupported_media_type"


def test_upload_requires_a_file_field(client):
    r = client.post("/api/documents/upload", headers=ADMIN, data={}, content_type="multipart/form-data")
    assert r.status_code == 400
    r = client.post("/api/documents/upload", headers=ADMIN, data={"file": (io.BytesIO(b"x"), "")},
                    content_type="multipart/form-data")
    assert r.status_code == 400


@pytest.mark.parametrize("name,data", [
    ("empty.txt", b""), ("blank.txt", b"  \n "), ("fake.pdf", b"this is not a pdf"),
    ("binary.txt", bytes(range(256)) * 4), ("blank.pdf", make_pdf([[]])),
])
def test_upload_rejects_empty_or_unreadable_documents_with_422_and_keeps_nothing(app_st, name, data):
    app, st = app_st
    r = upload(app.test_client(), name, data)
    assert r.status_code == 422 and r.json["error"]["code"] == "document_error"
    assert not (st.ingestion.knowledge_dir / name).exists()


def test_upload_over_the_size_limit_is_413_json(tmp_path):
    app, _ = make_app(tmp_path, max_upload_mb=1)
    r = upload(app.test_client(), "big.txt", b"a" * (2 * 1024 * 1024))
    assert r.status_code == 413 and r.is_json
    assert r.json["error"]["code"] == "payload_too_large" and "1 MB" in r.json["error"]["message"]


def test_upload_filename_cannot_escape_the_knowledge_folder(app_st, tmp_path):
    app, st = app_st
    r = upload(app.test_client(), "../../evil.txt", b"Totally harmless text about evil plans.")
    assert r.status_code == 201 and r.json["filename"] == "evil.txt"
    assert (st.ingestion.knowledge_dir / "evil.txt").exists()
    assert not (tmp_path.parent / "evil.txt").exists() and not (tmp_path / "evil.txt").exists()


# ================================================================== GET /api/documents
def test_list_documents_returns_ids_and_metadata(client):
    body = client.get("/api/documents", headers=ADMIN).json
    names = {d["filename"] for d in body["documents"]}
    assert names == {"support_policy.txt", "account_guide.txt", "billing_policy.txt", "long_manual.txt", "handbook.pdf"}
    assert body["total_documents"] == 5 and body["total_chunks"] > 5
    pdf = next(d for d in body["documents"] if d["filename"] == "handbook.pdf")
    assert pdf["file_type"] == "pdf" and pdf["page_count"] == 3 and pdf["chunks"] >= 3
    assert len(pdf["document_id"]) == 16 and pdf["indexed_at"] and pdf["size_bytes"] > 0


# ================================================================== DELETE /api/documents/{id}
def doc_id(client, filename):
    docs = client.get("/api/documents", headers=ADMIN).json["documents"]
    return next(d["document_id"] for d in docs if d["filename"] == filename)


def test_delete_by_document_id_removes_chunks_and_file(app_st):
    app, st = app_st
    c = app.test_client()
    before = c.get("/api/documents", headers=ADMIN).json["total_chunks"]
    r = c.delete(f"/api/documents/{doc_id(c, 'billing_policy.txt')}", headers=ADMIN)
    assert r.status_code == 200 and r.json["deleted"] is True and r.json["filename"] == "billing_policy.txt"
    assert not (st.ingestion.knowledge_dir / "billing_policy.txt").exists()
    assert c.get("/api/documents", headers=ADMIN).json["total_chunks"] < before
    gone = post_chat(c, "What is the refund period in days?").json
    assert gone["used_knowledge_base"] is False and gone["sources"] == []


def test_delete_unknown_document_is_404(client):
    for ident in ("0123456789abcdef", "nothing.txt", "..", "%2e%2e"):
        r = client.delete(f"/api/documents/{ident}", headers=ADMIN)
        assert r.status_code == 404 and r.json["error"]["code"] == "not_found", ident
    assert client.delete("/api/documents/", headers=ADMIN).status_code in (404, 405)


def test_delete_by_filename_still_works_and_is_idempotent_404_afterwards(client):
    assert client.delete("/api/documents/support_policy.txt", headers=ADMIN).status_code == 200
    assert client.delete("/api/documents/support_policy.txt", headers=ADMIN).status_code == 404


def test_reindex_endpoint_reports_the_sync_result(client):
    body = client.post("/api/documents/reindex", headers=ADMIN).json
    assert len(body["unchanged"]) == 5 and body["failed"] == {} and body["indexed"] == {}


# ================================================================== security: CORS
def test_cors_allows_only_the_configured_frontend_origin(client):
    ok = client.get("/api/health", headers={"Origin": ORIGIN})
    assert ok.headers["Access-Control-Allow-Origin"] == ORIGIN
    for bad in ("http://evil.example", "http://localhost:3000", ORIGIN + ".evil.com", "null"):
        r = client.get("/api/health", headers={"Origin": bad})
        assert "Access-Control-Allow-Origin" not in r.headers, bad


def test_cors_preflight_for_chat_and_admin_headers(client):
    r = client.options("/api/chat", headers={
        "Origin": ORIGIN, "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type"})
    assert r.status_code in (200, 204)
    assert r.headers["Access-Control-Allow-Origin"] == ORIGIN
    assert "Content-Type" in r.headers["Access-Control-Allow-Headers"]
    r = client.options("/api/documents/x", headers={
        "Origin": ORIGIN, "Access-Control-Request-Method": "DELETE", "Access-Control-Request-Headers": "x-api-key"})
    assert "DELETE" in r.headers["Access-Control-Allow-Methods"]
    assert "X-API-Key" in r.headers["Access-Control-Allow-Headers"]
    bad = client.options("/api/chat", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "POST"})
    assert "Access-Control-Allow-Origin" not in bad.headers


def test_cors_origins_are_normalised_and_validated():
    assert parse_origins(" http://localhost:5173/ , https://app.example.com ,, ") == \
        ["http://localhost:5173", "https://app.example.com"]
    ok = Config(gemini_api_key="k", cors_origins=["https://app.example.com"])
    ok.validate()
    for bad in ("localhost:3000", "https://app.example.com/path", "ftp://x.com"):
        with pytest.raises(ConfigurationError, match="CORS_ORIGINS"):
            Config(gemini_api_key="k", cors_origins=[bad]).validate()


# ================================================================== security: abuse + leakage
def test_chat_rate_limit_returns_429_with_retry_after(tmp_path):
    app, _ = make_app(tmp_path, rate_limit_chat=3)
    c = app.test_client()
    assert [post_chat(c).status_code for _ in range(3)] == [200, 200, 200]
    r = post_chat(c)
    assert r.status_code == 429 and r.json["error"]["code"] == "too_many_requests"
    assert int(r.headers["Retry-After"]) >= 1
    assert c.get("/api/health").status_code == 200           # health is never limited


def test_wrong_admin_keys_are_rate_limited_too(tmp_path):
    app, _ = make_app(tmp_path, rate_limit_admin=3)
    c = app.test_client()
    codes = [c.get("/api/documents", headers={"X-API-Key": f"guess{i}"}).status_code for i in range(5)]
    assert codes == [401, 401, 401, 429, 429]


def test_unexpected_errors_never_leak_internal_details(app_st):
    app, st = app_st

    def explode(*a, **k):
        raise RuntimeError(f"db password=hunter2 key={FAKE_GEMINI_KEY} /srv/app/secret.py line 42")
    st.rag.answer = explode
    r = post_chat(app.test_client())
    text = r.get_data(as_text=True)
    assert r.status_code == 500 and r.json["error"]["code"] == "internal_error"
    assert r.json["error"]["message"] == "Something went wrong on the server."
    for leaked in ("hunter2", FAKE_GEMINI_KEY, "/srv/app", "RuntimeError", "Traceback"):
        assert leaked not in text
    assert r.json["error"]["request_id"] == r.headers["X-Request-ID"]


def test_upstream_failures_return_502_with_a_generic_message(app_st):
    app, st = app_st

    def fail(*a, **k):
        raise UpstreamError("The AI service is temporarily unavailable.", code="ai_unavailable")
    st.rag.answer = fail
    r = post_chat(app.test_client())
    assert r.status_code == 502 and r.json["error"]["code"] == "ai_unavailable"


def test_the_gemini_key_never_appears_in_any_response(app_st):
    app, _ = app_st
    c = app.test_client()
    responses = [
        c.get("/api/health"), post_chat(c), post_chat(c, "What is the capital of France?"),
        c.post("/api/chat", json={}), c.get("/api/nope"), c.put("/api/chat"),
        c.get("/api/documents"), c.get("/api/documents", headers=ADMIN),
        upload(c, "x.exe", b"1"), upload(c, "e.txt", b""),
    ]
    for r in responses:
        blob = r.get_data(as_text=True) + str(dict(r.headers))
        assert FAKE_GEMINI_KEY not in blob and "AIza" not in blob


def test_error_and_success_responses_have_consistent_json_shapes(client):
    for r in (client.get("/api/nope"), client.put("/api/chat"), client.post("/api/chat", json={})):
        assert r.is_json and set(r.json) == {"error"}
        assert set(r.json["error"]) == {"code", "message", "request_id"}
    assert client.get("/api/nope").status_code == 404 and client.put("/api/chat").status_code == 405


def test_security_headers_are_set_on_api_responses(client):
    h = client.get("/api/health").headers
    assert h["X-Content-Type-Options"] == "nosniff" and h["Cache-Control"] == "no-store"
    assert h["Referrer-Policy"] == "no-referrer" and len(h["X-Request-ID"]) == 12
