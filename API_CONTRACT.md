# Chatbot API Contract (v1)

Base URL: local `http://localhost:5000` · production `https://<your-service>.onrender.com`
All bodies are JSON unless stated. All errors share one shape (see "Errors").
CORS: your frontend's origin must be listed in the backend's `CORS_ORIGINS` (no trailing slash, no path).
The API is **stateless**: the frontend keeps the conversation and sends recent turns as `history`.
Every response carries an `X-Request-ID` header; errors repeat it as `error.request_id`.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/api/health` | none | Backend status |
| POST | `/api/chat` | none (rate limited) | Ask a question |
| GET | `/api/documents` | `X-API-Key` | List indexed documents |
| POST | `/api/documents/upload` | `X-API-Key` | Upload and index a PDF/TXT (`POST /api/documents` also works) |
| DELETE | `/api/documents/{document_id}` | `X-API-Key` | Delete a document and its chunks |
| POST | `/api/documents/reindex` | `X-API-Key` | Sync the index with the `knowledge_docs/` folder |

## GET /api/health
`200` when healthy, `503` with `"status": "degraded"` if the vector database fails. Makes no Gemini call.
```json
{ "status": "ok", "version": "1.0.0", "time": "2026-12-13T09:30:00+00:00",
  "chat_model": "gemini-3.8-flash", "embedding_model": "gemini-embedding-2",
  "indexed_chunks": 20, "ready": true, "indexing": false, "uploads_enabled": true }
```
`ready` is `false` until at least one document is indexed. `indexing` is `true` while the start-up indexing runs in the background (first deploy, or an empty/wiped vector DB).

## POST /api/chat
Request:
```json
{ "message": "What is the maximum file size for assignment uploads?",
  "history": [ { "role": "user", "content": "Hi" }, { "role": "assistant", "content": "Hello! How can I help?" } ] }
```
- `message`: string, required, non-empty after trimming, max 2000 characters.
- `history`: optional array of `{role: "user"|"assistant", content: string}`; only the last 6 turns are used.

Response `200`:
```json
{ "answer": "The maximum file size is 25 MB. Upload one file in PDF or DOCX format.",
  "sources": [ { "source": "student_portal_guide.pdf", "page": 2, "score": 0.515,
                 "snippet": "Chapter 2: Submitting Assignments Open the course page..." } ],
  "used_knowledge_base": true }
```
- `sources` lists only the documents the answer was based on. `source` is the filename; `page` is `null` for TXT files; `score` is similarity (higher is closer).
- When the knowledge base has no answer: `used_knowledge_base` is `false`, `sources` is `[]`, and `answer` says so.

Errors: `400 validation_error`, `429 too_many_requests` (+ `Retry-After` header), `502` AI/vector-DB failure, `500`.

## GET /api/documents
Header `X-API-Key: <ADMIN_API_KEY>`.
```json
{ "documents": [ { "document_id": "b59ba4d8b183ce22", "filename": "student_portal_guide.pdf",
                   "chunks": 5, "file_type": "pdf", "title": "Student Portal User Guide",
                   "page_count": 4, "size_bytes": 1842, "indexed_at": "2026-12-13T09:12:44+00:00" } ],
  "total_documents": 1, "total_chunks": 5 }
```

## POST /api/documents/upload
Header `X-API-Key`, `multipart/form-data` with one field named `file` (`.pdf` or `.txt`, max `MAX_UPLOAD_MB`, default 10 MB).
```js
const form = new FormData(); form.append("file", fileInput.files[0]);
fetch(`${API_URL}/api/documents/upload`, { method: "POST", headers: { "X-API-Key": key }, body: form });
// do NOT set Content-Type yourself - the browser adds the multipart boundary
```
Response `201` (new or updated) or `200` (nothing to do):
```json
{ "document_id": "b59ba4d8b183ce22", "filename": "gym.txt", "status": "indexed", "chunks": 1 }
```
`status` is `indexed`, `updated` (same filename, new content), `unchanged` (identical file already indexed) or `duplicate` (identical content under another name; adds `"duplicate_of"`). Optional `warnings` array (e.g. blank PDF pages).
Errors: `400` no file, `401`, `413` too large, `415` not PDF/TXT, `422` empty/corrupt/encrypted/scanned file.
A file is only saved on the server if it was indexed successfully.

## DELETE /api/documents/{document_id}
Header `X-API-Key`. Use the `document_id` from the list (a filename is also accepted).
`200`: `{ "deleted": true, "document_id": "b59ba4d8b183ce22", "filename": "gym.txt" }` · `404` if unknown.

## POST /api/documents/reindex
Header `X-API-Key`. Returns `indexed`, `updated`, `unchanged`, `duplicates`, `removed`, `skipped`, `failed`, `warnings`, `total_chunks`.

## Errors
```json
{ "error": { "code": "validation_error", "message": "'message' is required and must be a non-empty string.", "request_id": "3f9c1a7e2b10" } }
```
Messages are safe to show to users; internal details are only written to the server log under the same `request_id`.

| HTTP | code | Meaning |
|---|---|---|
| 400 | validation_error | Bad input |
| 401 | unauthorized | Missing/invalid `X-API-Key` (or admin disabled) |
| 404 | not_found | Unknown route or document |
| 405 | method_not_allowed | Wrong HTTP method |
| 413 | payload_too_large | Upload over the size limit |
| 415 | unsupported_media_type | Not a PDF/TXT file |
| 422 | document_error / response_blocked | File unreadable, or the AI declined the request |
| 429 | too_many_requests / rate_limited | Per-IP limit or Gemini quota; retry after `Retry-After` seconds |
| 502 | ai_unavailable / ai_config_error / vector_db_error / empty_response | Upstream failure |
| 500 | internal_error | Unexpected server error |
