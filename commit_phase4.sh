#!/usr/bin/env bash
# Phase 4 (API + frontend integration): one commit per file.
# Run from inside the backend folder.
# Lists only files added or changed in this phase.
set -e

git add app/version.py
git commit -m "Add app version"
git push

git add app/errors.py
git commit -m "Add API error types"
git push

git add app/config.py
git commit -m "Add rate limit and CORS settings"
git push

git add app/services/chroma_service.py
git commit -m "Add document listing"
git push

git add app/api/rate_limit.py
git commit -m "Add rate limiter"
git push

git add app/api/routes.py
git commit -m "Update API routes"
git push

git add app/__init__.py
git commit -m "Add security headers and CORS"
git push

git add frontend-integration/chatApi.js
git commit -m "Add frontend API client"
git push

git add frontend-integration/smoke.mjs
git commit -m "Add frontend client smoke test"
git push

git add tests/sdk_stubs.py
git commit -m "Update CORS test stand-in"
git push

git add tests/conftest.py
git commit -m "Make test environment configurable"
git push

git add tests/test_api.py
git commit -m "Update API tests"
git push

git add tests/test_http_api.py
git commit -m "Add HTTP API tests"
git push

git add tests/test_frontend_client.py
git commit -m "Add live frontend client test"
git push

git add tests/serve_offline.py
git commit -m "Add offline demo server"
git push

git add .env.example
git commit -m "Update environment example"
git push

git add render.yaml
git commit -m "Update Render config"
git push

git add API_CONTRACT.md
git commit -m "Update API contract"
git push

git add README.md
git commit -m "Update README"
git push

git add commit_phase4.sh
git commit -m "Add phase 4 commit script"
git push
