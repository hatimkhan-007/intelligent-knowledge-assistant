# FYP Chatbot Backend

Flask + Google Gemini + ChromaDB RAG backend. Answers questions using your PDF/TXT documents.

## How it works
`question → Gemini embedding → ChromaDB similarity search → grounded prompt → Gemini answer + sources`

## Project structure
| Path | Purpose |
|---|---|
| `wsgi.py` | Entry point (gunicorn / local run) |
| `app/__init__.py` | App factory: CORS, error handlers, services, auto-ingest |
| `app/config.py` | All settings from environment variables (python-dotenv) |
| `app/errors.py` | Custom exceptions + uniform JSON error responses |
| `app/api/routes.py` | HTTP endpoints only (no business logic) |
| `app/api/auth.py` | `X-API-Key` guard for admin endpoints |
| `app/ai_models.py` | Model settings only: generation settings, embedding model families, dimensions |
| `app/services/gemini_client.py` | Shared client creation, error mapping and retry/backoff |
| `app/services/gemini_service.py` | Gemini text generation with fallback model |
| `app/services/embedding_service.py` | Gemini embeddings (task types / prefixes per model) |
| `app/services/chroma_service.py` | ChromaDB storage, update, delete and semantic search |
| `app/services/document_processor.py` | PDF/TXT reading and chunking |
| `app/services/ingestion_service.py` | File → chunks → embeddings → Chroma |
| `app/services/rag_pipeline.py` | Retrieval + prompt building + answer |
| `app/services/container.py` | Wires services together |
| `knowledge_base/` | Put your PDF/TXT documents here |
| `scripts/` | `ingest.py` (index docs, `--reset`), `check_gemini.py` (verify key/models), `verify_integration.py` (live end-to-end check) |
| `tests/` | Offline tests (no API key needed) |
| `render.yaml` | Render deployment blueprint |
| `API_CONTRACT.md` | Endpoints for frontend integration |

## Local setup
Requires Python 3.11+ (tested on 3.12).
```bash
cd chatbot-backend
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env              # Windows: copy .env.example .env
```
Edit `.env`: set `GEMINI_API_KEY` (free key: https://aistudio.google.com/apikey) and `ADMIN_API_KEY` (any long random string).

Verify your key and model names (recommended before first run):
```bash
python -m scripts.check_gemini
```
Index your documents (copy PDF/TXT files into `knowledge_base/` first):
```bash
python -m scripts.ingest
```
Run:
```bash
python wsgi.py                    # http://localhost:5000
```
Test:
```bash
curl http://localhost:5000/api/health
curl -X POST http://localhost:5000/api/chat -H "Content-Type: application/json" -d '{"message":"How do I reset my password?"}'
```
Run automated tests: `pytest`

Live end-to-end check of Gemini + embeddings + ChromaDB (uses a temporary database):
```bash
python -m scripts.verify_integration
```

### Models and embeddings
- Chat: `GEMINI_CHAT_MODEL` (default `gemini-3.8-flash`) with automatic fallback to `GEMINI_FALLBACK_MODEL`.
- Embeddings: `gemini-embedding-2` (default) or `gemini-embedding-001`. `gemini-embedding-2` does not accept
  `task_type`, so the service writes the retrieval task into the text; `gemini-embedding-001` uses
  `RETRIEVAL_DOCUMENT` / `RETRIEVAL_QUERY`. All vectors are `EMBEDDING_DIMENSIONS` long and unit length.
- ChromaDB remembers which model/dimension filled it and refuses to start with a different one.
  After changing either setting run `python -m scripts.ingest --reset`.

## Environment variables
| Variable | Required | Default | Description |
|---|---|---|---|
| `GEMINI_API_KEY` | yes | – | Google AI Studio key |
| `ADMIN_API_KEY` | for admin endpoints | – | Value clients send as `X-API-Key` |
| `CORS_ORIGINS` | yes in prod | localhost dev ports in example | Comma-separated frontend origins |
| `GEMINI_CHAT_MODEL` | no | `gemini-2.5-flash` | Check with `scripts.check_gemini` |
| `GEMINI_EMBEDDING_MODEL` | no | `gemini-embedding-001` | |
| `EMBEDDING_DIMENSIONS` | no | `768` | Changing it requires re-indexing (delete `data/chroma`) |
| `CHROMA_PERSIST_DIR` | no | `./data/chroma` | |
| `KNOWLEDGE_BASE_DIR` | no | `./knowledge_base` | |
| `AUTO_INGEST_ON_START` | no | `true` | Index `knowledge_base/` if DB is empty |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | no | `1000` / `150` | |
| `TOP_K` / `MAX_DISTANCE` | no | `4` / `0.65` | Retrieval; raise `MAX_DISTANCE` if good answers are rejected |
| `ASSISTANT_NAME` / `ASSISTANT_SCOPE` | no | generic | Tune to your project domain |
| `SECRET_KEY`, `LOG_LEVEL`, `MAX_UPLOAD_MB`, `MAX_HISTORY_TURNS`, `MAX_MESSAGE_CHARS` | no | see `.env.example` | |

## Deploy on Render
1. Push to GitHub.
2. Render → New → Blueprint (uses `render.yaml`), or New Web Service with:
   Build `pip install -r requirements.txt`, Start `gunicorn wsgi:app --workers 1 --threads 4 --timeout 120 --bind 0.0.0.0:$PORT`.
3. Set `GEMINI_API_KEY`, `ADMIN_API_KEY`, `CORS_ORIGINS` in the dashboard.
4. **Storage note:** Render's free tier disk is wiped on each deploy/restart. With `AUTO_INGEST_ON_START=true` the documents committed in `knowledge_base/` are re-indexed automatically. Documents uploaded through the API are lost unless you attach a paid persistent disk (set `CHROMA_PERSIST_DIR` and `KNOWLEDGE_BASE_DIR` to its mount path).
5. Keep **one** gunicorn worker (ChromaDB local storage is not multi-process safe).

## Security notes
- `.env` is git-ignored; never commit keys. Rotate any key that was ever committed.
- Admin endpoints are disabled unless `ADMIN_API_KEY` is set.
- Keep the Gemini key server-side only.
