"""Post-deployment smoke test against a RUNNING backend (local or on Render). Standard library only.

    python -m scripts.smoke_deployed --url https://fyp-chatbot-backend.onrender.com \
        --origin https://your-frontend.example.com \
        --known "When is the support team available?"  [--admin-key ...]

Maps to the deployment checklist in DEPLOYMENT.md (health, Gemini, Chroma, indexing, RAG, unknown
questions, sources, CORS, admin protection). Exit code 0 only if every check passed.
Restart persistence (checklist 11) needs a restart in between: run `--phase before` / `--phase after`.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

results: list[tuple[str, bool, str]] = []


def call(base, method, path, body=None, headers=None, timeout=90):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json", **(headers or {})} if body is not None else dict(headers or {})
    req = urllib.request.Request(base + path, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode()
            return r.status, (json.loads(raw) if raw.startswith(("{", "[")) else raw), dict(r.headers)
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        return e.code, (json.loads(raw) if raw.startswith(("{", "[")) else raw), dict(e.headers)
    except (urllib.error.URLError, TimeoutError, OSError) as e:   # server down, DNS, TLS, timeout
        return 0, f"connection failed: {getattr(e, 'reason', e)}", {}


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True, help="backend base URL, no trailing slash")
    ap.add_argument("--origin", help="your frontend origin, to test CORS")
    ap.add_argument("--known", default="When is the support team available?", help="question your documents answer")
    ap.add_argument("--unknown", default="What is the airspeed velocity of an unladen swallow?")
    ap.add_argument("--admin-key", default=os.getenv("ADMIN_API_KEY", ""))
    ap.add_argument("--phase", choices=["before", "after"], help="restart-persistence test: run 'before', restart the service, run 'after'")
    ap.add_argument("--state-file", default=".smoke_state.json")
    a = ap.parse_args()
    base = a.url.rstrip("/")

    s, health, _ = call(base, "GET", "/api/health", timeout=120)   # first call may wake a sleeping free service
    check("Backend answers /api/health with 200", s == 200 and isinstance(health, dict), f"HTTP {s}")
    if not isinstance(health, dict):
        return finish()
    check("ChromaDB is accessible (status ok)", health.get("status") == "ok")
    check("Knowledge documents are indexed", (health.get("indexed_chunks") or 0) > 0 and health.get("ready"),
          f"{health.get('indexed_chunks')} chunks, indexing={health.get('indexing')}")

    s, body, _ = call(base, "POST", "/api/chat", {"message": a.known}, {"Origin": a.origin} if a.origin else {})
    ok = s == 200 and isinstance(body, dict) and body.get("used_knowledge_base") and body.get("answer")
    check("Gemini + RAG answer a question the documents cover", ok, f"HTTP {s}")
    check("Sources are returned", ok and bool(body.get("sources")),
          ", ".join(f"{x['source']}" + (f" p.{x['page']}" if x.get("page") else "") for x in (body or {}).get("sources", [])[:3]))
    if ok:
        print("       answer:", body["answer"][:200].replace("\n", " "))

    s, body, _ = call(base, "POST", "/api/chat", {"message": a.unknown})
    check("A question outside the documents is declined without sources",
          s == 200 and isinstance(body, dict) and not body.get("sources") and not body.get("used_knowledge_base"),
          f"HTTP {s}")

    s, body, _ = call(base, "POST", "/api/chat", {"message": ""})
    check("Invalid input gives a clean 400 JSON error", s == 400 and isinstance(body, dict) and "error" in body)

    if a.origin:
        s, _, h = call(base, "OPTIONS", "/api/chat", headers={
            "Origin": a.origin, "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type"})
        allow = {k.lower(): v for k, v in h.items()}.get("access-control-allow-origin")
        check("CORS preflight allows your frontend origin", allow == a.origin, f"Allow-Origin={allow}")
        s, _, h = call(base, "OPTIONS", "/api/chat", headers={
            "Origin": "https://evil.example.com", "Access-Control-Request-Method": "POST"})
        allow = {k.lower(): v for k, v in h.items()}.get("access-control-allow-origin")
        check("CORS blocks an unlisted origin", allow in (None, ""), f"Allow-Origin={allow}")

    s, _, _ = call(base, "GET", "/api/documents", headers={"X-API-Key": "definitely-wrong-key"})
    check("Admin endpoints reject a wrong key", s in (401, 403, 503), f"HTTP {s}")
    if a.admin_key:
        s, docs, _ = call(base, "GET", "/api/documents", headers={"X-API-Key": a.admin_key})
        check("Admin endpoints accept the real key", s == 200, f"HTTP {s}")

    if a.phase == "before":
        json.dump({"chunks": health.get("indexed_chunks")}, open(a.state_file, "w"))
        print(f"\nSaved chunk count to {a.state_file}. Now restart the service in Render, then run with --phase after.")
    elif a.phase == "after":
        try:
            before = json.load(open(a.state_file))["chunks"]
        except (OSError, KeyError, ValueError):
            before = None
        check("Index survived the restart (same chunk count)", before is not None and before == health.get("indexed_chunks"),
              f"before={before} after={health.get('indexed_chunks')}")
    return finish()


def finish():
    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed." + (f" FAILED: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
