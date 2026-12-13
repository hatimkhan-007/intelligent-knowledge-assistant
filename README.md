# FYP Chatbot Backend

Flask + Google Gemini + ChromaDB RAG backend. Answers questions **only from your own PDF/TXT documents**, cites the
file and page it used, and says so when the documents do not contain the answer.

* Deploying? Read **[DEPLOYMENT.md](DEPLOYMENT.md)** (Render steps, checklist, readiness report, remaining issues).
* Building a frontend? Read **[API_CONTRACT.md](API_CONTRACT.md)**.

## Architecture
```
                        ┌──────────────────────────── Flask app (Gunicorn on Render) ───────────────────────────┐
 React frontend ──HTTPS─▶  /api/chat ─▶ RagPipeline ─▶ EmbeddingService ─▶ Gemini Embedding API                  │
 (any origin in          │                    │  ▲                                                               │
  CORS_ORIGINS)          │                    ▼  │ top-K chunks + distances                                      │
                         │                ChromaService (PersistentClient) ◀── /var/data/chroma (Render disk)    │
                         │                    │ filtered, numbered context                                      │
                         │                    ▼                                                                 │
                         │               GeminiService ─▶ Gemini chat model (+ fallback model) ─▶ answer + [n]   │
                         │                                                                                      │
 Admin (X-API-Key) ──────▶  /api/documents* ─▶ IngestionService ─▶ DocumentProcessor (PDF/TXT → chunks) ─▶ embeddings ─▶ Chroma
                         └──────────────────────────────────────────────────────────────────────────────────────┘
```
`question → embedding → ChromaDB similarity search → relevance filter → grounded prompt → Gemini answer + sources`

## Technology stack
| Layer | Technology |
|---|---|
| Web framework | Flask 3 (app factory), flask-cors |
| Production server | Gunicorn (1 worker, 4 threads) |
| LLM | Google Gemini via `google-genai` (`gemini-3.8-flash`, fallback `gemini-3.5-flash-lite`) |
| Embeddings | `gemini-embedding-2` (or `gemini-embedding-001`), 768 dimensions |
| Vector database | ChromaDB 1.x `PersistentClient`, cosine distance |
| Documents | `pypdf` for PDFs, plain text |
| Config | environment variables + python-dotenv |
| Hosting | Render (paid web service + persistent disk) |
| Tests | pytest (offline, no API key needed) |

## Project structure
| Path | Purpose |
|---|---|
| `wsgi.py` | Entry point (`gunicorn wsgi:app -c gunicorn.conf.py`; `python wsgi.py` for local dev only) |
| `gunicorn.conf.py` | Production server settings (1 worker, threads, timeouts, logging) |
| `render.yaml` | Render Blueprint (service, disk, env vars) |
| `requirements.txt` / `requirements-dev.txt` | Runtime dependencies / plus pytest |
| `.python-version` | Python version for local tools (Render uses `PYTHON_VERSION`) |
| `app/__init__.py` | App factory: CORS, request ids + access log, security headers, startup checks, auto-ingest |
| `app/config.py` | All settings from environment variables + production safety checks |
| `app/startup.py` | First-boot document seeding and background indexing |
| `app/errors.py` | Exceptions + uniform JSON error responses |
| `app/api/` | `routes.py` (HTTP endpoints), `auth.py` (admin key), `rate_limit.py` |
| `app/ai_models.py` | Generation settings, embedding model families and dimensions |
| `app/services/` | `gemini_client`, `gemini_service`, `embedding_service`, `chroma_service`, `document_processor`, `ingestion_service`, `rag_pipeline`, `container` |
| `app/utils/logging_setup.py` | Logging with API-key redaction |
| `knowledge_docs/` | Your PDF/TXT documents (samples included - replace them) |
| `scripts/` | `ingest.py`, `check_gemini.py`, `verify_integration.py`, `rag_eval.py`, `check_secrets.py`, `smoke_deployed.py` |
| `eval/questions.json` | Question set for `rag_eval.py` |
| `frontend-integration/` | `chatApi.js` browser client + `smoke.mjs` |
| `tests/` | Offline tests; `tests/serve_offline.py` is a key-free demo backend |
| `docs/EXAMPLE_OUTPUTS.md`, `API_CONTRACT.md`, `DEPLOYMENT.md` | Documentation |

## Installation
Requires Python 3.11+ (Render config pins 3.12.3).
```bash
cd chatbot-backend
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements-dev.txt     # runtime + pytest (use requirements.txt for runtime only)
cp .env.example .env              # Windows: copy .env.example .env
```
Edit `.env`: set `GEMINI_API_KEY` (free key: https://aistudio.google.com/apikey) and `ADMIN_API_KEY` (any long random string).
`.env` is git-ignored; never commit it.

## Run locally
```bash
python -m scripts.check_gemini     # verifies your key and model names
python -m scripts.ingest           # indexes knowledge_docs/ (or let AUTO_INGEST_ON_START do it)
python wsgi.py                     # http://localhost:5000  (needs FLASK_ENV=development in .env)
```
```bash
curl http://localhost:5000/api/health
curl -X POST http://localhost:5000/api/chat -H "Content-Type: application/json" \
     -d '{"message":"How do I reset my password?"}'
```
Run the production server locally the same way Render does (Linux/macOS/WSL): `gunicorn wsgi:app -c gunicorn.conf.py`.
Tests: `pytest` (offline). Live Gemini + Chroma check: `python -m scripts.verify_integration`.
No API key? `python -m tests.serve_offline` starts the same API with stand-in AI so you can test the frontend wiring.

### With the frontend (local)
1. Backend: `.env` with `GEMINI_API_KEY`, `ADMIN_API_KEY` and `CORS_ORIGINS` (e.g. `http://localhost:5173`), then `python wsgi.py`.
2. Frontend: set the API URL variable of your bundler (`VITE_API_URL`, `REACT_APP_API_URL` or `NEXT_PUBLIC_API_URL`) to
   `http://localhost:5000`, restart the dev server.
3. `CORS_ORIGINS` must equal the address in the browser bar (scheme + host + port; `localhost` and `127.0.0.1` differ).
4. Client code: `frontend-integration/chatApi.js`. Never put `GEMINI_API_KEY` (or a public `ADMIN_API_KEY`) in the frontend.

## API documentation
Full request/response examples and error codes: **[API_CONTRACT.md](API_CONTRACT.md)**.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/api/health` | none | `status`, `ready`, `indexing`, `indexed_chunks`; 503 if the vector DB fails. No Gemini call |
| POST | `/api/chat` | none, rate limited | `{message, history?}` → `{answer, sources[], used_knowledge_base}` |
| GET | `/api/documents` | `X-API-Key` | List indexed documents |
| POST | `/api/documents/upload` | `X-API-Key` | Upload + index a PDF/TXT (`multipart`, field `file`) |
| DELETE | `/api/documents/<id>` | `X-API-Key` | Delete a document and its chunks |
| POST | `/api/documents/reindex` | `X-API-Key` | Sync the index with the knowledge folder |

Errors always look like `{"error": {"code", "message", "request_id"}}`; the same id appears in the `X-Request-ID` header and the server log.

## Knowledge ingestion
Add PDF/TXT files to the knowledge folder (`knowledge_docs/` locally; `/var/data/knowledge_docs` on Render), then index them in
any of three ways: `python -m scripts.ingest`, `POST /api/documents/reindex`, or upload one file with `POST /api/documents/upload`.
`python -m scripts.ingest --reset` wipes the index first (required after changing the embedding model or dimensions).

### Behaviour of an ingestion run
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
Defaults are in `app/config.py`; every variable is documented in `.env.example`.

| Variable | Required | Default | Description |
|---|---|---|---|
| `GEMINI_API_KEY` | **yes** | - | Google AI Studio key (secret) |
| `ADMIN_API_KEY` | for admin endpoints | - | Sent as `X-API-Key`. 16+ chars in production (secret) |
| `CORS_ORIGINS` | **yes in production** | localhost ports (example file) | Comma-separated exact frontend origins, no path/trailing slash |
| `SECRET_KEY` | **yes in production** | placeholder | 16+ chars; the app refuses to start with the placeholder in production |
| `FLASK_ENV` | no | `production` | `development` only locally (enables the Flask debug server) |
| `LOG_LEVEL` | no | `INFO` | |
| `TRUST_PROXY` | no | `false` | `true` on Render (real client IP for rate limiting) |
| `CHROMA_PERSIST_DIR` | no | `./data/chroma` | **On Render: `/var/data/chroma`** (inside the disk) |
| `CHROMA_COLLECTION` | no | `fyp_knowledge` | |
| `KNOWLEDGE_DOCS_DIR` | no | `./knowledge_docs` | On Render: `/var/data/knowledge_docs` |
| `SEED_DOCS_DIR` | no | `./knowledge_docs` | Copied into `KNOWLEDGE_DOCS_DIR` once, when that folder has no documents |
| `PERSISTENT_DISK_PATH` | no | `/var/data` | Only used to warn when Chroma is outside the disk on Render |
| `AUTO_INGEST_ON_START` | no | `true` | Index the knowledge folder at startup if the vector DB is empty |
| `AUTO_INGEST_BACKGROUND` | no | `true` | Do that in a background thread (health checks answer immediately) |
| `GEMINI_CHAT_MODEL` / `GEMINI_FALLBACK_MODEL` | no | `gemini-3.8-flash` / `gemini-3.5-flash-lite` | Check with `scripts.check_gemini` |
| `GEMINI_EMBEDDING_MODEL` | no | `gemini-embedding-2` | Changing it needs `python -m scripts.ingest --reset` |
| `EMBEDDING_DIMENSIONS` | no | `768` | Same |
| `GEMINI_TEMPERATURE`, `GEMINI_MAX_OUTPUT_TOKENS`, `GEMINI_TIMEOUT_SECONDS`, `GEMINI_MAX_RETRIES`, `EMBEDDING_BATCH_SIZE` | no | `0.3`, `2048`, `60`, `2`, `50` | |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | no | `1000` / `150` | Characters; changing them re-indexes on the next sync |
| `TOP_K`, `MAX_DISTANCE`, `RETRIEVAL_RELATIVE_MARGIN`, `MAX_CONTEXT_CHARS` | no | `5`, `0.65`, `0.2`, `12000` | **Tune `MAX_DISTANCE` with `scripts.rag_eval`** |
| `RAG_TEMPERATURE`, `QUERY_REWRITE`, `MAX_HISTORY_TURNS`, `MAX_MESSAGE_CHARS` | no | `0.2`, `true`, `6`, `2000` | |
| `MAX_UPLOAD_MB` | no | `10` | |
| `RATE_LIMIT_CHAT_PER_MINUTE` / `RATE_LIMIT_ADMIN_PER_MINUTE` | no | `20` / `30` | Per client IP, `0` disables |
| `ASSISTANT_NAME` / `ASSISTANT_SCOPE` | no | generic | Persona; tune to your project |
| `GUNICORN_WORKERS` / `GUNICORN_THREADS` / `GUNICORN_TIMEOUT` | no | `1` / `4` / `120` | Keep workers at 1 (Chroma local store, in-memory rate limiter) |
| `PYTHON_VERSION` | Render only | `3.12.3` | Full version number |

## Deploy on Render (summary)
Full guide, checklist, recovery procedures and the readiness report: **[DEPLOYMENT.md](DEPLOYMENT.md)**.
1. `python -m scripts.check_secrets`, then push to GitHub (`render.yaml` must be in the repo root).
2. Render → New → **Blueprint** → select the repo → enter `GEMINI_API_KEY`, `ADMIN_API_KEY`, `CORS_ORIGINS`.
3. Build `pip install -r requirements.txt`; start `gunicorn wsgi:app -c gunicorn.conf.py`; health check `/api/health`.
4. **Persistence needs a paid plan + disk** mounted at `/var/data` with `CHROMA_PERSIST_DIR=/var/data/chroma`. On the free plan
   the filesystem is wiped on every restart: documents committed in `knowledge_docs/` are re-indexed on each start, uploads are lost.
5. Verify with `python -m scripts.smoke_deployed --url https://<service>.onrender.com --origin https://<frontend>`.

## Troubleshooting
| Symptom | Likely cause and fix |
|---|---|
| Build fails on `pip install` | A version range in `requirements.txt` does not exist for your Python. Read the error, adjust the range. Check `PYTHON_VERSION` is a full version (e.g. `3.12.3`) |
| Service crashes at start: `Unsafe production configuration` | `SECRET_KEY` placeholder/short, `ADMIN_API_KEY` under 16 chars, or `FLASK_ENV=development` on Render. The message names the variable |
| Crash: `GEMINI_API_KEY is not set` | Add it in Render → Environment (it is a dashboard secret, not in git) |
| Deploy "fails health check" or times out | Start command must bind `$PORT` (use `gunicorn.conf.py`); look at the logs for a traceback; `/api/health` returns 503 if the vector store cannot open |
| Browser shows a CORS error | `CORS_ORIGINS` must contain the frontend's exact origin (`https://x.vercel.app`, no trailing slash/path; `http` vs `https` and `www` matter). Check the `Config:` warnings in the logs. Redeploy after editing |
| Chat answers "I don't have information" for everything | `/api/health` → `indexed_chunks` is 0 or `indexing` is true (wait). Otherwise `MAX_DISTANCE` is too strict for the real embeddings: run `python -m scripts.rag_eval` |
| Answers drift to unrelated documents | `MAX_DISTANCE` too loose: lower it (same tool) |
| Index is empty after every restart | Chroma is not on a disk. Log line `Config: CHROMA_PERSIST_DIR is not under /var/data` confirms it. Use a paid plan with a disk, or accept re-indexing (free plan) |
| Startup crash: `The vector database was built with model ...` | You changed `GEMINI_EMBEDDING_MODEL` or `EMBEDDING_DIMENSIONS`. Run `python -m scripts.ingest --reset` (Render Shell), restart |
| `429 rate_limited` | Per-IP limit (`Retry-After` header) or Gemini quota. Raise the limit or check your Google quota |
| `502 ai_unavailable` / `ai_config_error` | Gemini unreachable, key invalid, or model name wrong: `python -m scripts.check_gemini` |
| Uploads return 401 | `ADMIN_API_KEY` not set on the server, or the `X-API-Key` header does not match |
| Out-of-memory restarts on Render | Choose a larger instance type (`1c-2g`) |
| First request after idle is slow (free plan) | The service was asleep (~1 min to wake) and is re-indexing |
| Logs | Render → Logs. Each request line ends with `rid=<id>`; error responses return the same `request_id` |

## Security notes
- `.env`, keys, virtual environments and `data/` are git-ignored; run `python -m scripts.check_secrets` before every push. Rotate any key that was ever committed.
- Admin endpoints are disabled unless `ADMIN_API_KEY` is set; wrong keys count against the rate limit.
- API errors return generic messages with a request id; details and tracebacks stay in the server log, where API keys are masked.
- Keep the Gemini key server-side only.
