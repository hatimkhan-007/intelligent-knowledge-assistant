import io

H = {"X-API-Key": "secret"}


def upload(client, name="faq.txt", text="Support is open Monday to Friday from 9 AM to 5 PM."):
    return client.post("/api/documents", headers=H,
                       data={"file": (io.BytesIO(text.encode()), name)},
                       content_type="multipart/form-data")


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json["status"] == "ok"


def test_chat_validation(client):
    assert client.post("/api/chat", json={}).status_code == 400
    assert client.post("/api/chat", json={"message": "  "}).status_code == 400
    assert client.post("/api/chat", data="x").status_code == 400
    assert client.post("/api/chat", json={"message": "hi", "history": [{"role": "bad", "content": "x"}]}).status_code == 400
    assert client.post("/api/chat", json={"message": "x" * 5000}).status_code == 400


def test_error_shape_is_consistent(client):
    r = client.post("/api/chat", json={})
    assert set(r.json["error"]) == {"code", "message", "request_id"}
    assert r.json["error"]["request_id"] == r.headers["X-Request-ID"]
    assert client.get("/api/nope").json["error"]["code"] == "not_found"


def test_admin_requires_key(client):
    assert client.get("/api/documents").status_code == 401
    assert client.get("/api/documents", headers={"X-API-Key": "wrong"}).status_code == 401


def test_upload_chat_with_sources_then_delete(client, env):
    _, _, gemini = env
    r = upload(client)
    assert r.status_code == 201 and r.json["chunks"] >= 1

    r = client.post("/api/chat", json={"message": "When is support open Monday to Friday?",
                                       "history": [{"role": "user", "content": "hi"},
                                                   {"role": "assistant", "content": "hello"}]})
    assert r.status_code == 200
    assert r.json["answer"] == "fake answer"
    assert r.json["used_knowledge_base"] is True
    assert r.json["sources"][0]["source"] == "faq.txt"
    assert "Monday to Friday" in gemini.last_system
    assert len(gemini.last_contents) == 3  # 2 history + current

    assert client.get("/api/documents", headers=H).json["documents"][0]["filename"] == "faq.txt"
    assert client.delete("/api/documents/faq.txt", headers=H).status_code == 200
    assert client.delete("/api/documents/faq.txt", headers=H).status_code == 404


def test_irrelevant_question_has_no_sources(client):
    upload(client)
    r = client.post("/api/chat", json={"message": "zzz qqq xxx"})
    assert r.status_code == 200 and r.json["sources"] == []


def test_bad_upload_rejected_and_not_kept(client, env):
    assert upload(client, name="x.exe").status_code == 415
    assert upload(client, name="empty.txt", text="   ").status_code == 422
    assert not (env[0].config["APP_CONFIG"].knowledge_dir / "empty.txt").exists()


def test_reindex(client, env):
    kdir = env[0].config["APP_CONFIG"].knowledge_dir
    kdir.mkdir(parents=True, exist_ok=True)
    (kdir / "a.txt").write_text("Alpha beta gamma.")
    r = client.post("/api/documents/reindex", headers=H)
    assert r.status_code == 200 and r.json["ingested"]["a.txt"] == 1


def test_cors_allowed_origin(client):
    r = client.get("/api/health", headers={"Origin": "http://localhost:3000"})
    assert r.headers.get("Access-Control-Allow-Origin") == "http://localhost:3000"
    r = client.get("/api/health", headers={"Origin": "http://evil.com"})
    assert "Access-Control-Allow-Origin" not in r.headers


def test_upload_reports_status_and_skips_duplicates(client, env):
    first = upload(client)
    assert first.status_code == 201 and first.json["status"] == "indexed"
    again = upload(client)                                   # identical file, same name
    assert again.status_code == 200 and again.json["status"] == "unchanged"
    twin = upload(client, name="faq_copy.txt")               # identical content, new name
    assert twin.status_code == 200 and twin.json["status"] == "duplicate"
    assert twin.json["duplicate_of"] == "faq.txt"
    assert not (env[0].config["APP_CONFIG"].knowledge_dir / "faq_copy.txt").exists()
    changed = upload(client, text="Support is open Monday to Saturday from 10 AM to 4 PM.")
    assert changed.status_code == 201 and changed.json["status"] == "updated"
    assert len(client.get("/api/documents", headers=H).json["documents"]) == 1


def test_chat_sources_include_page_and_snippet_for_pdf(client):
    from tests.pdf_builder import make_pdf
    pdf = make_pdf([["Intro page."], ["Late submissions are accepted for up to 48 hours."]])
    r = client.post("/api/documents", headers=H, data={"file": (io.BytesIO(pdf), "guide.pdf")},
                    content_type="multipart/form-data")
    assert r.status_code == 201
    chat = client.post("/api/chat", json={"message": "How many hours are late submissions accepted?"})
    src = chat.json["sources"][0]
    assert chat.json["used_knowledge_base"] and src["source"] == "guide.pdf" and src["page"] == 2
    assert "48 hours" in src["snippet"] and set(src) == {"source", "page", "score", "snippet"}


def test_reindex_reports_removed_and_unchanged(client, env):
    kdir = env[0].config["APP_CONFIG"].knowledge_dir
    upload(client)
    (kdir / "faq.txt").unlink()
    r = client.post("/api/documents/reindex", headers=H)
    assert r.json["removed"] == ["faq.txt"] and r.json["total_chunks"] == 0
