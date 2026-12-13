# Deploying to Render

> **Status: NOT deployed.** I (the assistant) have no access to your Render account, so nothing here has been
> run on Render. Everything below is prepared configuration plus exact manual steps. Sections marked
> **verified offline** were tested in a sandbox that used test stand-ins for Gemini, ChromaDB and flask-cors
> (see [What was and was not verified](#what-was-and-was-not-verified)).

## 1. Choose a plan (this decides whether the vector index survives restarts)

| | **Paid web service + persistent disk** (recommended, `render.yaml`) | **Free web service** |
|---|---|---|
| ChromaDB survives restart / redeploy | **Yes** (stored on the disk) | **No**: the filesystem is wiped on every deploy, restart and idle spin-down |
| Documents uploaded through the API survive | Yes | No |
| After a restart | Index is already there, nothing is re-embedded | Documents from the repo are re-embedded on every start (Gemini embedding calls, 1-2 min of "not ready") |
| Idle behaviour | Always on | Spins down after 15 min idle; ~1 min to wake |
| Zero-downtime deploys / scaling | Not available with a disk (one instance, brief downtime on deploy) | n/a |

Render facts used (from Render's documentation, read 2026-12-13): disks attach to paid web services only; a disk
cannot be mounted at `/`, `/opt`, `/opt/render`, `/opt/render/project(/src)`, `/home`, `/etc`; only data under the
mount path persists; the disk is **not** available during the build command; automatic snapshots are taken
every 24 hours and kept 7 days. Prices change, so check Render's pricing page before you create the service.

## 2. Deploy with the Blueprint (paid plan + disk)

1. **Where `render.yaml` goes.** Render reads it from the **root of the GitHub repository**.
   Your commit scripts use the layout `<repo>/chatbot-backend/...`, so the commit script for this phase copies the
   file to `<repo>/render.yaml` (it keeps `rootDir: chatbot-backend`). If your repo root is instead the folder
   that holds `app/` and `wsgi.py`, delete the `rootDir` line.
2. Push to GitHub (`bash commit_phase5.sh`, see section 9). Run `python -m scripts.check_secrets` first.
3. Render dashboard → **New → Blueprint** → connect the GitHub repo → Render shows the service and the disk.
4. Fill the three prompts (asked once, never stored in git):
   * `GEMINI_API_KEY` - your Google AI Studio key.
   * `ADMIN_API_KEY` - a random value of 16+ characters (e.g. `python -c "import secrets; print(secrets.token_urlsafe(32))"`).
   * `CORS_ORIGINS` - your frontend origin, e.g. `https://my-fyp.vercel.app` (scheme + host, **no path, no trailing slash**).
     Several origins are comma-separated. If you do not have a frontend URL yet, put a placeholder and edit it later
     (Environment tab → save → Render redeploys).
5. **Apply**. Watch the logs: build installs `requirements.txt`, then you should see
   `Starting env=production ...`, `Seeded N document(s)...`, `Auto-ingest on start: {...}`.
6. Run the smoke test from your own computer (section 6).

### Same thing by hand (no Blueprint)
New → Web Service → connect repo →

| Field | Value |
|---|---|
| Language / Runtime | Python 3 |
| Root Directory | `chatbot-backend` (leave empty if `app/` is at the repo root) |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `gunicorn wsgi:app -c gunicorn.conf.py` |
| Health Check Path | `/api/health` |
| Instance type | a paid one (needed for a disk). If it is killed for memory, pick a larger one |
| Advanced → Add Disk | Name `chatbot-data`, Mount Path `/var/data`, Size `1 GB` |
| Environment | see section 3 |

No `Procfile` is needed: Render does not use it; the start command is set in the dashboard or `render.yaml`.

## 3. Environment variables on Render

| Variable | Value | Notes |
|---|---|---|
| `GEMINI_API_KEY` | your key | **secret**, dashboard only |
| `ADMIN_API_KEY` | 16+ random chars | **secret**; without it upload/delete/reindex are disabled |
| `CORS_ORIGINS` | `https://your-frontend` | exact browser origin |
| `SECRET_KEY` | auto-generated | app refuses to start with the placeholder |
| `FLASK_ENV` | `production` | the app refuses `development` on Render |
| `TRUST_PROXY` | `true` | real client IP behind Render's proxy (rate limiting) |
| `CHROMA_PERSIST_DIR` | `/var/data/chroma` | **must be under the disk mount** |
| `KNOWLEDGE_DOCS_DIR` | `/var/data/knowledge_docs` | uploaded originals live here |
| `SEED_DOCS_DIR` | `./knowledge_docs` | repo documents, copied once on first boot |
| `PERSISTENT_DISK_PATH` | `/var/data` | used only to warn if Chroma is outside the disk |
| `PYTHON_VERSION` | `3.12.3` | must be a full version number |
| `GEMINI_*`, `EMBEDDING_DIMENSIONS`, `LOG_LEVEL`, ... | see `README.md` | defaults are fine |

Startup safety checks (`Config.production_check`): the server **refuses to start** with a placeholder/short
`SECRET_KEY`, an `ADMIN_API_KEY` under 16 characters, or `FLASK_ENV=development` on Render. It **warns** (log lines
starting `Config:`) about empty/wildcard/localhost-only CORS, a missing admin key, and a Chroma path outside the disk.

## 4. How storage, ingestion and recovery work

```
Repo knowledge_docs/  --(first boot only, if disk folder is empty)-->  /var/data/knowledge_docs/  --ingest-->  /var/data/chroma/
                                                                              ^ uploads / deletes via the admin API
```

* **Restart or redeploy** - the disk is re-attached; Chroma opens with its data; `auto-ingest` is skipped because
  the index is not empty; nothing is re-embedded. *(verified offline: `test_index_survives_a_restart_without_new_embedding_calls`)*
* **Empty index but documents present** (first deploy, or the Chroma folder was deleted) - the app indexes
  `KNOWLEDGE_DOCS_DIR` in a background thread, so health checks answer immediately. `/api/health` shows
  `"indexing": true, "ready": false` until it finishes. *(verified offline)*
* **Brand-new disk** - the folder is empty, so the repo documents are copied in once, then indexed.
  Documents you later delete are **not** re-seeded on the next restart. *(verified offline)*
* **Changed an embedding model or `EMBEDDING_DIMENSIONS`** - Chroma refuses to open a mismatched index (by design).
  In the Render **Shell** tab run `python -m scripts.ingest --reset`, then restart.
* **Re-sync after editing files on the disk** - `POST /api/documents/reindex` (admin key) or `python -m scripts.ingest`.
  Unchanged files cost no embedding calls.
* **Disk damaged or accidentally emptied** - redeploy (rebuilds the index from `KNOWLEDGE_DOCS_DIR`), or restore a
  disk snapshot from the dashboard (snapshots every 24 h, kept 7 days; restoring discards newer changes).
* **Disk lost completely** - the repo copy of your documents re-seeds it. **Documents that only ever existed as
  uploads are gone**, so keep an original of every document (in the repo's `knowledge_docs/` or on your computer).
  Treat uploads as a convenience, not as backup.

**Free plan** (not recommended for permanent knowledge): in `render.yaml` set `plan: free`, delete the `disk:` block
and the `PERSISTENT_DISK_PATH`, `KNOWLEDGE_DOCS_DIR`, `SEED_DOCS_DIR` entries, and set
`CHROMA_PERSIST_DIR=./data/chroma`. Commit your documents in `knowledge_docs/`; they are re-indexed after every wake-up.
The log warning about an ephemeral Chroma path is then expected. Uploads are lost on restart.

## 5. Connect the frontend
1. Copy the backend URL from Render (`https://<service>.onrender.com`).
2. In the frontend's **host** (Vercel/Netlify/Render Static) set the API URL variable (`VITE_API_URL`,
   `REACT_APP_API_URL` or `NEXT_PUBLIC_API_URL`, depending on the bundler) to that URL and rebuild.
   These variables are baked in at build time, so a rebuild is required after changing them.
3. Put the frontend's exact origin into the backend's `CORS_ORIGINS` and save (the service redeploys).
4. Never put `GEMINI_API_KEY` in the frontend, and do not ship `ADMIN_API_KEY` in a public site.

## 6. Final deployment checklist

Run the automated part from any computer (standard library only; first request may take about a minute if the service was asleep):
```bash
python -m scripts.smoke_deployed --url https://<service>.onrender.com \
  --origin https://<your-frontend> --admin-key "$ADMIN_API_KEY" \
  --known "<a question your documents answer>" --phase before
# Render dashboard -> Manual Deploy -> "Restart service" (or Restart), wait until it is Live, then:
python -m scripts.smoke_deployed --url https://<service>.onrender.com --origin https://<your-frontend> --phase after
```

| # | Check | How | Verified here? |
|---|---|---|---|
| 1 | Backend starts successfully | Render logs show `Starting env=production`, no traceback; service status **Live** | **No** - needs Render. Offline: app factory + production checks tested; Gunicorn itself was never run (not installed in my sandbox) |
| 2 | Health endpoint works | `curl https://<service>/api/health` → `"status":"ok"` | Offline: yes (stand-in stack). Real: **No** |
| 3 | Gemini API works | smoke test "Gemini + RAG answer..." passes; or `python -m scripts.check_gemini` locally | **No** - real Gemini was never called |
| 4 | ChromaDB is accessible | health `status: ok` and `indexed_chunks` a number | Offline stand-in only. Real ChromaDB: **No** |
| 5 | Knowledge documents are indexed | health `ready: true`, `indexed_chunks > 0`; `GET /api/documents` lists them | Offline: yes. Real: **No** |
| 6 | RAG answers relevant questions | smoke test known-question check; try your own questions | Offline pipeline: yes (tests, transcripts). Real model quality: **No** |
| 7 | Unknown questions handled | smoke test unknown-question check (no sources, no invented answer) | Offline: yes. Real: **No** - needs `MAX_DISTANCE` calibration (`python -m scripts.rag_eval`) |
| 8 | Sources returned | smoke test "Sources are returned" (file + page) | Offline: yes. Real: **No** |
| 9 | Frontend connects to the deployed backend | open the deployed frontend, send a message, check the browser Network tab for a 200 from the Render URL | **No** - your frontend code was never provided to me |
| 10 | CORS works | smoke test CORS checks; browser console shows no CORS error | Offline with a stand-in CORS layer: yes. Real flask-cors: **No** |
| 11 | Survives a restart with persistent storage | `--phase before`, restart, `--phase after` → same chunk count; logs say `Vector store holds N chunk(s); skipping auto-ingest` | Offline (reopening Chroma stand-in on the same folder): yes. Real disk on Render: **No** |

## 7. What was and was not verified

**Verified (in my sandbox):** 219 offline tests pass (32 of them new for deployment: production config rules,
restart persistence, first-boot seeding, background indexing, error/secret hygiene, Render file consistency,
smoke-script behaviour); mutation checks showed those tests fail when the safeguards are broken; the whole API was run
as a real HTTP server and exercised with `curl` and the smoke script; the secret scanner finds planted keys and `.env` files.

**Not verified (impossible here):** any Render deployment; real Gemini calls; the real `chromadb`, `flask-cors`, `gunicorn`
packages (the sandbox has no network installs, so tests use stand-ins for the first two and Gunicorn was only checked by
loading `gunicorn.conf.py` as plain Python); `pip install -r requirements.txt` on a clean machine (version ranges other than
`google-genai` were not checked against PyPI); memory use on a 512 MB instance; your frontend.

## 8. Production-readiness report

| Area | State |
|---|---|
| Production server | Ready: Gunicorn (`gunicorn.conf.py`, 1 worker × 4 threads), no debug server (`wsgi.py` refuses it outside development) |
| Configuration | Ready: everything from env vars; fail-fast on unsafe production values; `.env.example` documents all |
| CORS | Ready in code (explicit origins, validated, normalised). Real-browser check pending (item 10) |
| Logging | Ready: stdout/stderr (Render captures), one access line per request with request id and latency, API keys redacted (tested), health checks logged at DEBUG only |
| Error handling | Ready: JSON errors with request id; unexpected errors return a generic message; secrets and paths never in the body (tested) |
| Health check | Ready: `/api/health` (no Gemini call, 503 if the vector store fails, `ready` / `indexing` flags) |
| Persistence | Ready **on a paid plan with the disk**; ephemeral on free (documented, warned at startup) |
| Recovery | Ready: seed, auto re-index, `reindex`, `--reset`, snapshots; manual steps documented |
| GitHub hygiene | Ready: `.gitignore` extended, `scripts/check_secrets.py`, runtime/dev requirements split |
| Real-world AI quality | **Not proven** - never run with real Gemini embeddings |
| Deployment | **Not performed** |

### Remaining issues (honest list)
1. **Nothing has been deployed or tested on Render.** First deploy may reveal build errors (unverified dependency version ranges, Python version) - send me the build log if it fails.
2. **Real Gemini / ChromaDB / flask-cors never executed.** Run `python -m pytest` (live test included) and `python -m scripts.verify_integration` on your machine with a key.
3. **`MAX_DISTANCE=0.65` is a guess** for real embeddings. Run `python -m scripts.rag_eval` against your real documents and set the value it suggests, otherwise answers may be wrongly refused or unrelated documents accepted.
4. **Frontend not wired.** I never received your React code, so Phase 4 task 2 and checklist item 9 are open.
5. **Memory**: 512 MB (`0.5c-512mb`) is unverified for ChromaDB + Gunicorn. Out-of-memory restarts mean choosing `1c-2g`.
6. **A disk means a single instance and no zero-downtime deploys** (short outage on each deploy). Fine for an FYP, not for scale-out.
7. **Rate limiter is in memory**: resets on restart and is per instance. `/api/chat` is public and each call costs Gemini quota, so set a quota/budget alert in Google AI Studio.
8. **Admin key**: anything that uploads documents from a public browser UI would expose `ADMIN_API_KEY`. Use admin operations from a private tool, or add real user login.
9. **Indexing races**: while the first background index runs, chat gets the honest "no information" answer (see `ready`/`indexing` in health); an admin upload during that window is not coordinated with it. Harmless in practice, not locked.
10. **No backups beyond daily disk snapshots** (same account); keep original documents elsewhere.
11. **No CI, metrics or alerting**; logs are plain text, not JSON. Add Render log streaming/alerts if you need them.
12. **Secret scan covers the working tree, not git history.** If a key was ever committed earlier, rotate it.
13. **Repo layout**: `render.yaml` must sit at the repository root (see section 2).

## 9. Publishing to GitHub
```bash
cd chatbot-backend && python -m scripts.check_secrets   # must print OK
cd .. && bash chatbot-backend/commit_phase5.sh          # one commit per file, then pushes
```
Never commit `.env`, API keys, `venv/`, `node_modules/` or the `data/` folder (all git-ignored). If your repo root is the
parent of `chatbot-backend`, also keep a root-level `.gitignore` with at least: `.env`, `.env.*` (except `!.env.example`),
`venv/`, `.venv/`, `node_modules/`, `__pycache__/`, `data/`, `*.pem`, `*.key`.
