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
| `app/services/document_processor.py` | PDF/TXT validation, extraction, cleaning, chunking, page tracking, metadata |
| `app/services/ingestion_service.py` | File → chunks → embeddings → Chroma; skips duplicates, updates, deletes, prunes |
| `app/services/rag_pipeline.py` | Retrieval filtering, grounded prompt, refusal handling, cited sources |
| `app/services/container.py` | Wires services together |
| `knowledge_docs/` | Put your PDF/TXT documents here (samples included - replace them) |
| `eval/questions.json` | Question set for `scripts/rag_eval.py` |
| `docs/EXAMPLE_OUTPUTS.md` | Example questions with actual pipeline outputs |
| `frontend-integration/` | `chatApi.js` (browser API client for your React app) and `smoke.mjs` (live test of it) |
| `scripts/` | `ingest.py` (index docs, `--reset`), `check_gemini.py`, `verify_integration.py`, `rag_eval.py` (live RAG quality + threshold tuning) |
| `tests/` | Offline tests (no API key needed); `tests/serve_offline.py` is a key-free demo backend |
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
Index your documents (copy PDF/TXT files into `knowledge_docs/` first):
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

## Running the backend and the frontend together (local)
1. **Backend** (terminal 1): set `GEMINI_API_KEY`, `ADMIN_API_KEY` and `CORS_ORIGINS` in `.env`, then `python wsgi.py` -> `http://localhost:5000`.
   Check: `curl http://localhost:5000/api/health`.
2. **Frontend** (terminal 2): put the backend URL in the frontend's env file (variable name depends on the bundler:
   Vite `VITE_API_URL`, Create React App `REACT_APP_API_URL`, Next.js `NEXT_PUBLIC_API_URL`), value `http://localhost:5000`,
   then `npm install && npm run dev` (or `npm start`). Restart the dev server after editing env files.
3. `CORS_ORIGINS` must contain the exact address shown in the browser bar for the frontend (scheme + host + port, e.g.
   `http://localhost:5173`; `localhost` and `127.0.0.1` are different origins).
4. No API key yet? `python -m tests.serve_offline` starts the same API with stand-in AI so you can test the wiring.
5. Never put `GEMINI_API_KEY` in the frontend. `ADMIN_API_KEY` must not be shipped in a public site either.

Frontend client: `frontend-integration/chatApi.js` (see its header comment). Contract: `API_CONTRACT.md`.

## Document ingestion
`python -m scripts.ingest` (or `POST /api/documents/reindex`) synchronises `knowledge_docs/` with ChromaDB:

| Situation | What happens | Embedding API calls |
|---|---|---|
| New file | `indexed` | yes |
| Same file, same chunk settings | `unchanged` (matched by SHA-256 of the file) | **none** |
| Same content under another filename | `duplicate` (skipped, reports `duplicate_of`) | none |
| File edited | `updated`: new chunks written, stale ones removed | yes |
| File deleted from the folder | `removed` from the index (`prune`) | none |
| Empty / corrupt / encrypted / scanned PDF / binary / too large | reported under `failed`; other files continue; a previously indexed version stays searchable | none |

Every chunk stores `filename`, `page` (PDFs), `chunk_index`, `chunk_id`, `content_hash`, `file_type`,
`title`, `page_count`, `chunk_config` and `indexed_at`. PDF text is cleaned (ligatures, hyphenated line
breaks, repeated headers/footers and page numbers) and chunks never cross a page boundary.

## Hallucination control
1. **Absolute threshold** - hits with cosine distance above `MAX_DISTANCE` never reach the model.
2. **Relative cut-off** - hits more than `RETRIEVAL_RELATIVE_MARGIN` behind the best hit are dropped.
3. **Strict prompt** - answer only from `<context>`, cite blocks as `[n]`, otherwise reply `[[NO_ANSWER]]`.
4. **Honest sources** - only chunks the model cited are returned (with page and snippet); a refusal returns none.
5. **Nothing relevant retrieved** - the model gets an empty context and may only do small talk.

`MAX_DISTANCE` depends on the embedding model. After adding your own documents run
`python -m scripts.rag_eval` (edit `eval/questions.json` first): it prints the best distance for every
question and suggests a value that separates answerable from unanswerable questions.
See `docs/EXAMPLE_OUTPUTS.md` for example questions with actual outputs.

## Environment variables
| Variable | Required | Default | Description |
|---|---|---|---|
| `GEMINI_API_KEY` | yes | – | Google AI Studio key |
| `ADMIN_API_KEY` | for admin endpoints | – | Value clients send as `X-API-Key` |
| `CORS_ORIGINS` | yes in prod | localhost dev ports in example | Comma-separated frontend origins |
| `GEMINI_CHAT_MODEL` | no | `gemini-3.8-flash` | Check with `scripts.check_gemini` |
| `GEMINI_EMBEDDING_MODEL` | no | `gemini-embedding-2` | |
| `EMBEDDING_DIMENSIONS` | no | `768` | Changing it requires `python -m scripts.ingest --reset` |
| `CHROMA_PERSIST_DIR` | no | `./data/chroma` | |
| `KNOWLEDGE_DOCS_DIR` | no | `./knowledge_docs` | (old name `KNOWLEDGE_BASE_DIR` still works) |
| `AUTO_INGEST_ON_START` | no | `true` | Index `knowledge_docs/` if the DB is empty |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | no | `1000` / `150` | Characters; size >= 200, overlap < size/2. Changing them re-indexes on next sync |
| `TOP_K` | no | `5` | Candidates fetched from ChromaDB |
| `MAX_DISTANCE` | no | `0.65` | Cosine-distance ceiling; **tune with `scripts.rag_eval`** |
| `RETRIEVAL_RELATIVE_MARGIN` | no | `0.2` | Drop hits farther than this from the best hit |
| `RAG_TEMPERATURE` / `QUERY_REWRITE` | no | `0.2` / `true` | Low temperature; rewrite follow-up questions before searching |
| `RATE_LIMIT_CHAT_PER_MINUTE` / `RATE_LIMIT_ADMIN_PER_MINUTE` | no | `20` / `30` | Per client IP; `0` disables |
| `TRUST_PROXY` | no | `false` | `true` behind Render/nginx so the real client IP is used |
| `ASSISTANT_NAME` / `ASSISTANT_SCOPE` | no | generic | Tune to your project domain |
| `SECRET_KEY`, `LOG_LEVEL`, `MAX_UPLOAD_MB`, `MAX_HISTORY_TURNS`, `MAX_MESSAGE_CHARS` | no | see `.env.example` | |

## Deploy on Render
1. Push to GitHub.
2. Render → New → Blueprint (uses `render.yaml`), or New Web Service with:
   Build `pip install -r requirements.txt`, Start `gunicorn wsgi:app --workers 1 --threads 4 --timeout 120 --bind 0.0.0.0:$PORT`.
3. Set `GEMINI_API_KEY`, `ADMIN_API_KEY`, `CORS_ORIGINS` in the dashboard.
4. **Storage note:** Render's free tier disk is wiped on each deploy/restart. With `AUTO_INGEST_ON_START=true` the documents committed in `knowledge_docs/` are re-indexed automatically. Documents uploaded through the API are lost unless you attach a paid persistent disk (set `CHROMA_PERSIST_DIR` and `KNOWLEDGE_DOCS_DIR` to its mount path).
5. Keep **one** gunicorn worker (ChromaDB local storage is not multi-process safe).

## Security notes
- `.env` is git-ignored; never commit keys. Rotate any key that was ever committed.
- Admin endpoints are disabled unless `ADMIN_API_KEY` is set.
- Keep the Gemini key server-side only.
