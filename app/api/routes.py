"""HTTP layer only: validate input, call services, shape JSON. No business logic here."""
import logging
import re
from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, request
from werkzeug.utils import secure_filename

from app.api.auth import admin_required
from app.api.rate_limit import rate_limited
from app.errors import NotFoundError, UnsupportedFileTypeError, ValidationError
from app.services.chroma_service import make_doc_id
from app.version import __version__

log = logging.getLogger(__name__)
api = Blueprint("api", __name__, url_prefix="/api")

_DOC_ID = re.compile(r"^[0-9a-f]{16}$")


def _svc():
    return current_app.extensions["services"]


def _cfg():
    return current_app.config["APP_CONFIG"]


# ----------------------------------------------------------------------------- validation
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


def _clean_message(body) -> str:
    if not isinstance(body, dict):
        raise ValidationError("Request body must be a JSON object.")
    message = body.get("message")
    if not isinstance(message, str) or not message.strip():
        raise ValidationError("'message' is required and must be a non-empty string.")
    message = message.replace("\x00", "").strip()
    if not message:
        raise ValidationError("'message' is required and must be a non-empty string.")
    if len(message) > _cfg().max_message_chars:
        raise ValidationError(f"'message' must be at most {_cfg().max_message_chars} characters.")
    return message


# ----------------------------------------------------------------------------- public endpoints
@api.get("/health")
def health():
    """Cheap liveness/readiness check. Makes no Gemini call and exposes no secrets."""
    cfg, s = _cfg(), _svc()
    try:
        chunks = s.store.count()
        status, code = "ok", 200
    except Exception:
        log.exception("Health check: vector store unavailable")
        chunks, status, code = None, "degraded", 503
    return jsonify({
        "status": status,
        "version": __version__,
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "chat_model": cfg.chat_model,
        "embedding_model": cfg.embedding_model,
        "indexed_chunks": chunks,
        "ready": status == "ok" and bool(chunks),   # false until at least one document is indexed
        "uploads_enabled": bool(cfg.admin_api_key),
    }), code


@api.post("/chat")
@rate_limited("chat")
def chat():
    body = request.get_json(silent=True)
    if body is None:
        raise ValidationError("Request body must be JSON (Content-Type: application/json).")
    message = _clean_message(body)
    history = _clean_history(body.get("history"), _cfg().max_history_turns)
    result = _svc().rag.answer(message, history)
    return jsonify({
        "answer": result.answer,
        "sources": result.sources,
        "used_knowledge_base": result.used_knowledge_base,
    })


# ----------------------------------------------------------------------------- admin endpoints
@api.get("/documents")
@rate_limited("admin")      # outermost, so wrong-key guesses are rate limited too
@admin_required
def list_documents():
    docs = _svc().store.list_documents()
    return jsonify({"documents": docs, "total_documents": len(docs),
                    "total_chunks": _svc().store.count()})


@api.post("/documents/upload")
@api.post("/documents")          # original path, kept so existing clients keep working
@rate_limited("admin")      # outermost, so wrong-key guesses are rate limited too
@admin_required
def upload_document():
    file = request.files.get("file")
    if file is None or not file.filename:
        raise ValidationError("Upload a file using multipart field 'file'.")
    name = secure_filename(file.filename)
    if not name or not _svc().processor.is_supported(name):
        raise UnsupportedFileTypeError("Only .pdf and .txt files are supported.")

    # Indexed first, saved to the knowledge folder only if accepted (see IngestionService).
    result = _svc().ingestion.ingest_upload(name, file.read())
    body = result.to_dict()
    body.pop("document")
    body = {"document_id": make_doc_id(name), "filename": name, **body}
    return jsonify(body), 201 if result.changed else 200


@api.delete("/documents/<document_id>")
@rate_limited("admin")      # outermost, so wrong-key guesses are rate limited too
@admin_required
def delete_document(document_id: str):
    """Delete a document and all its chunks. Accepts the document_id (a filename also works)."""
    store = _svc().store
    filename = store.find_filename_by_doc_id(document_id) if _DOC_ID.match(document_id) else None
    if filename is None:
        filename = secure_filename(document_id)
        if not filename:
            raise NotFoundError("Document not found.")
    _svc().ingestion.delete_document(filename)          # raises NotFoundError if unknown
    return jsonify({"deleted": True, "document_id": make_doc_id(filename), "filename": filename})


@api.post("/documents/reindex")
@rate_limited("admin")      # outermost, so wrong-key guesses are rate limited too
@admin_required
def reindex():
    return jsonify(_svc().ingestion.ingest_directory())
