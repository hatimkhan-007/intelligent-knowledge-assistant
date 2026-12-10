"""HTTP layer only: validate input, call services, shape JSON. No business logic here."""
from flask import Blueprint, current_app, jsonify, request
from werkzeug.utils import secure_filename

from app.api.auth import admin_required
from app.errors import DocumentError, ValidationError

api = Blueprint("api", __name__, url_prefix="/api")


def _svc():
    return current_app.extensions["services"]


def _cfg():
    return current_app.config["APP_CONFIG"]


def _clean_history(raw, max_turns: int) -> list[dict]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValidationError("'history' must be a list.")
    out = []
    for item in raw[-max_turns * 2:]:
        if (not isinstance(item, dict) or item.get("role") not in ("user", "assistant")
                or not isinstance(item.get("content"), str)):
            raise ValidationError("Each history item needs role ('user'|'assistant') and content (string).")
        content = item["content"].strip()
        if content:
            out.append({"role": item["role"], "content": content[:_cfg().max_message_chars]})
    return out


@api.get("/health")
def health():
    s = _svc()
    return jsonify({
        "status": "ok",
        "chat_model": _cfg().chat_model,
        "embedding_model": _cfg().embedding_model,
        "indexed_chunks": s.store.count(),
    })


@api.post("/chat")
def chat():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ValidationError("Request body must be JSON.")
    message = body.get("message")
    if not isinstance(message, str) or not message.strip():
        raise ValidationError("'message' is required and must be a non-empty string.")
    message = message.strip()
    if len(message) > _cfg().max_message_chars:
        raise ValidationError(f"'message' must be at most {_cfg().max_message_chars} characters.")

    history = _clean_history(body.get("history"), _cfg().max_history_turns)
    result = _svc().rag.answer(message, history)
    return jsonify({
        "answer": result.answer,
        "sources": result.sources,
        "used_knowledge_base": result.used_knowledge_base,
    })


@api.get("/documents")
@admin_required
def list_documents():
    return jsonify({"documents": _svc().store.list_sources(), "total_chunks": _svc().store.count()})


@api.post("/documents")
@admin_required
def upload_document():
    file = request.files.get("file")
    if file is None or not file.filename:
        raise ValidationError("Upload a file using multipart field 'file'.")
    name = secure_filename(file.filename)
    if not name or not _svc().processor.is_supported(name):
        raise ValidationError("Only .pdf and .txt files are supported.")

    kdir = _cfg().knowledge_dir
    kdir.mkdir(parents=True, exist_ok=True)
    path = kdir / name
    file.save(path)
    try:
        chunks = _svc().ingestion.ingest_file(path)
    except Exception:
        path.unlink(missing_ok=True)  # don't keep files that failed to index
        raise
    return jsonify({"document": name, "chunks": chunks}), 201


@api.delete("/documents/<path:filename>")
@admin_required
def delete_document(filename: str):
    _svc().ingestion.delete_document(secure_filename(filename))
    return jsonify({"deleted": filename})


@api.post("/documents/reindex")
@admin_required
def reindex():
    return jsonify(_svc().ingestion.ingest_directory())
