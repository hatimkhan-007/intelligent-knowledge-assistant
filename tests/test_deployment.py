"""Deployment readiness: production config rules, persistence across restarts, Render files, secrets."""
import importlib.util
import logging
import re
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from app import create_app
from app.config import Config
from app.errors import ConfigurationError
from app.services.container import Services
from app.startup import seed_knowledge_dir
from tests.corpus import write_corpus
from tests.offline_stack import build_stack

ROOT = Path(__file__).resolve().parent.parent
GOOD = dict(env="production", secret_key="x" * 32, admin_api_key="a" * 24, gemini_api_key="k",
            cors_origins=["https://app.example.com"], on_render=False)


def cfg(**kw):
    return Config(**{**GOOD, **kw})


# ------------------------------------------------------------------ production configuration rules
def test_a_correct_production_config_has_no_errors_or_warnings():
    assert cfg().production_check() == ([], [])


@pytest.mark.parametrize("kw, fragment", [
    (dict(secret_key="change-me"), "SECRET_KEY"),
    (dict(secret_key="dev-only-change-me"), "SECRET_KEY"),
    (dict(secret_key="short"), "SECRET_KEY"),
    (dict(admin_api_key="tooshort"), "ADMIN_API_KEY"),
])
def test_unsafe_production_values_are_errors(kw, fragment):
    errors, _ = cfg(**kw).production_check()
    assert any(fragment in e for e in errors)


@pytest.mark.parametrize("kw, fragment", [
    (dict(admin_api_key=""), "ADMIN_API_KEY"),
    (dict(cors_origins=[]), "CORS_ORIGINS is empty"),
    (dict(cors_origins=["*"]), "'*'"),
    (dict(cors_origins=["http://localhost:5173"]), "localhost"),
])
def test_risky_production_values_are_warnings_not_errors(kw, fragment):
    errors, warnings = cfg(**kw).production_check()
    assert errors == [] and any(fragment in w for w in warnings)


def test_ephemeral_chroma_path_on_render_is_flagged_and_disk_path_is_not(tmp_path):
    bad = cfg(on_render=True, persistent_disk_path="/var/data", chroma_dir=Path("/opt/render/project/src/data/chroma"))
    assert any("EPHEMERAL" in w for w in bad.production_check()[1])
    good = cfg(on_render=True, persistent_disk_path="/var/data", chroma_dir=Path("/var/data/chroma"))
    assert good.production_check() == ([], [])


def test_development_flag_on_render_is_refused():
    errors, _ = cfg(env="development", on_render=True).production_check()
    assert errors


def test_real_start_refuses_an_unsafe_production_config(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr("app.services.container.build_services", lambda c: called.append(1))
    with pytest.raises(ConfigurationError, match="SECRET_KEY"):
        create_app(cfg(secret_key="change-me", chroma_dir=tmp_path / "c", knowledge_dir=tmp_path / "k"))
    assert not called          # nothing (Gemini client, Chroma) is built from an unsafe config


def test_real_start_logs_warnings_and_starts(tmp_path, monkeypatch, caplog):
    st = build_stack(write_corpus(tmp_path / "kb"), tmp_path / "chroma")
    services = Services(st.gemini, st.embedder, st.store, st.processor, st.ingestion, st.rag)
    monkeypatch.setattr("app.services.container.build_services", lambda c: services)
    with caplog.at_level(logging.WARNING):
        app = create_app(cfg(cors_origins=[], knowledge_dir=tmp_path / "kb", chroma_dir=tmp_path / "chroma",
                             auto_ingest_on_start=False))
    assert "CORS_ORIGINS is empty" in caplog.text
    assert app.test_client().get("/api/health").status_code == 200


# ------------------------------------------------------------------ persistence and recovery
def test_index_survives_a_restart_without_new_embedding_calls(tmp_path):
    kb, chroma = write_corpus(tmp_path / "kb"), tmp_path / "chroma"
    first = build_stack(kb, chroma)
    first.ingestion.ingest_directory()
    chunks = first.store.count()
    assert chunks > 0
    del first                                            # "process restarts"

    second = build_stack(kb, chroma)                     # same disk, brand-new objects
    assert second.store.count() == chunks
    assert second.client.models.embed_calls == []        # nothing re-embedded just to open it
    answer = second.rag.answer("When is the support team available?", [])
    assert answer.used_knowledge_base and answer.sources
    second.client.models.embed_calls.clear()             # (answering embeds the question; that is expected)

    resync = second.ingestion.ingest_directory()         # a re-sync after restart is a no-op
    assert second.client.models.embed_calls == []
    assert resync["unchanged"] and not resync["indexed"] and not resync["updated"] and not resync["removed"]
    assert second.store.count() == chunks


def test_app_restart_skips_auto_ingest_when_the_disk_already_has_an_index(tmp_path):
    kb, chroma = write_corpus(tmp_path / "kb"), tmp_path / "chroma"
    st = build_stack(kb, chroma)
    st.ingestion.ingest_directory()
    st2 = build_stack(kb, chroma)
    services = Services(st2.gemini, st2.embedder, st2.store, st2.processor, st2.ingestion, st2.rag)
    create_app(cfg(knowledge_dir=kb, chroma_dir=chroma, auto_ingest_on_start=True,
                   auto_ingest_background=False), services=services)
    assert st2.client.models.embed_calls == []


def test_empty_store_is_rebuilt_from_the_knowledge_folder_on_start(tmp_path):
    """The free-plan / lost-disk recovery path: documents in the repo are the source of truth."""
    kb, chroma = write_corpus(tmp_path / "kb"), tmp_path / "chroma"
    st = build_stack(kb, chroma)
    services = Services(st.gemini, st.embedder, st.store, st.processor, st.ingestion, st.rag)
    assert st.store.count() == 0
    create_app(cfg(knowledge_dir=kb, chroma_dir=chroma, auto_ingest_on_start=True,
                   auto_ingest_background=False), services=services)
    assert st.store.count() > 0


def test_background_indexing_keeps_health_responsive_and_reports_progress(tmp_path):
    kb, chroma = write_corpus(tmp_path / "kb"), tmp_path / "chroma"
    st = build_stack(kb, chroma)
    original = st.ingestion.ingest_directory
    st.ingestion.ingest_directory = lambda *a, **k: (time.sleep(0.4), original(*a, **k))[1]
    services = Services(st.gemini, st.embedder, st.store, st.processor, st.ingestion, st.rag)
    app = create_app(cfg(knowledge_dir=kb, chroma_dir=chroma, auto_ingest_on_start=True,
                         auto_ingest_background=True), services=services)
    client = app.test_client()
    first = client.get("/api/health").json
    assert first["indexing"] is True and first["ready"] is False      # answered while still indexing
    for _ in range(100):
        if not client.get("/api/health").json["indexing"]:
            break
        time.sleep(0.05)
    done = client.get("/api/health").json
    assert done["indexing"] is False and done["ready"] is True and done["indexed_chunks"] > 0


def test_failed_background_indexing_does_not_crash_or_stay_stuck(tmp_path, caplog):
    kb, chroma = write_corpus(tmp_path / "kb"), tmp_path / "chroma"
    st = build_stack(kb, chroma)

    def boom(*a, **k):
        raise RuntimeError("embedding service down")
    st.ingestion.ingest_directory = boom
    services = Services(st.gemini, st.embedder, st.store, st.processor, st.ingestion, st.rag)
    with caplog.at_level(logging.ERROR):
        app = create_app(cfg(knowledge_dir=kb, chroma_dir=chroma, auto_ingest_on_start=True,
                             auto_ingest_background=False), services=services)
    assert "Auto-ingest failed" in caplog.text
    health = app.test_client().get("/api/health").json
    assert health["indexing"] is False and health["ready"] is False


# ------------------------------------------------------------------ first-boot seeding of a fresh disk
def test_seed_copies_repo_documents_only_into_an_empty_target(tmp_path):
    seed = write_corpus(tmp_path / "seed")
    (seed / "notes.md").write_text("not a supported type")
    target = tmp_path / "disk" / "knowledge_docs"
    copied = seed_knowledge_dir(seed, target, (".pdf", ".txt"))
    assert copied > 0 and not (target / "notes.md").exists()
    assert sorted(p.name for p in target.iterdir()) == sorted(p.name for p in seed.iterdir() if p.suffix in (".pdf", ".txt"))

    # An admin deletes one document; a restart must NOT bring it back.
    gone = sorted(target.iterdir())[0]
    gone.unlink()
    assert seed_knowledge_dir(seed, target, (".pdf", ".txt")) == 0
    assert not gone.exists()


def test_seed_is_a_no_op_for_the_same_folder_or_a_missing_seed(tmp_path):
    kb = write_corpus(tmp_path / "kb")
    assert seed_knowledge_dir(kb, kb, (".txt",)) == 0
    assert seed_knowledge_dir(tmp_path / "missing", tmp_path / "t", (".txt",)) == 0


# ------------------------------------------------------------------ logging and error hygiene
def test_every_request_is_logged_with_status_and_request_id_but_health_is_quiet(tmp_path, caplog):
    st = build_stack(write_corpus(tmp_path / "kb"), tmp_path / "chroma")
    services = Services(st.gemini, st.embedder, st.store, st.processor, st.ingestion, st.rag)
    app = create_app(cfg(auto_ingest_on_start=False), services=services)
    client = app.test_client()
    with caplog.at_level(logging.INFO, logger="app"):
        client.get("/api/health")
        r = client.post("/api/chat", json={"message": ""})
    lines = [rec.getMessage() for rec in caplog.records]
    assert not any("/api/health" in ln for ln in lines)
    chat_line = next(ln for ln in lines if "/api/chat" in ln)
    assert "400" in chat_line and r.headers["X-Request-ID"] in chat_line


def test_internal_errors_never_leak_secrets_or_stack_traces(tmp_path):
    secret = "AIzaSyD-DUMMY-SECRET-0123456789abcdefghij"
    st = build_stack(write_corpus(tmp_path / "kb"), tmp_path / "chroma")

    def explode(*a, **k):
        raise RuntimeError(f"boom with {secret} and /var/data/chroma/path")
    st.rag.answer = explode
    services = Services(st.gemini, st.embedder, st.store, st.processor, st.ingestion, st.rag)
    app = create_app(cfg(gemini_api_key=secret, auto_ingest_on_start=False, rate_limit_chat=0), services=services)
    r = app.test_client().post("/api/chat", json={"message": "hello there"})
    body = r.get_data(as_text=True)
    assert r.status_code == 500
    assert secret not in body and "/var/data" not in body and "Traceback" not in body and "boom" not in body
    assert r.json["error"]["request_id"] == r.headers["X-Request-ID"]


# ------------------------------------------------------------------ Render / Gunicorn files match the project
def load_gunicorn_conf(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    spec = importlib.util.spec_from_file_location("gunicorn_conf_under_test", ROOT / "gunicorn.conf.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_gunicorn_uses_one_worker_threads_and_render_port(monkeypatch):
    monkeypatch.delenv("GUNICORN_WORKERS", raising=False)
    monkeypatch.setenv("WEB_CONCURRENCY", "8")          # must not override the single-process rule
    conf = load_gunicorn_conf(monkeypatch, PORT="12345")
    assert conf.workers == 1 and conf.threads >= 2
    assert conf.bind == "0.0.0.0:12345" and conf.timeout >= 60 and conf.accesslog is None


@pytest.fixture(scope="module")
def blueprint():
    return yaml.safe_load((ROOT / "render.yaml").read_text())["services"][0]


def test_blueprint_commands_match_the_real_project(blueprint):
    assert blueprint["runtime"] == "python" and blueprint["healthCheckPath"] == "/api/health"
    assert blueprint["buildCommand"] == "pip install -r requirements.txt"
    start = blueprint["startCommand"]
    assert start == "gunicorn wsgi:app -c gunicorn.conf.py"
    assert (ROOT / "wsgi.py").exists() and (ROOT / "gunicorn.conf.py").exists()
    assert re.search(r"^gunicorn[<>=]", (ROOT / "requirements.txt").read_text(), re.M)
    assert re.fullmatch(r"\d+\.\d+\.\d+", next(e["value"] for e in blueprint["envVars"] if e["key"] == "PYTHON_VERSION"))


def test_blueprint_disk_is_valid_and_everything_stateful_is_on_it(blueprint):
    disk = blueprint["disk"]
    forbidden = {"/", "/opt", "/opt/render", "/opt/render/project", "/opt/render/project/src",
                 "/home", "/home/render", "/etc", "/etc/secrets"}
    assert disk["mountPath"] not in forbidden and disk["sizeGB"] >= 1
    assert blueprint["plan"] != "free"                   # disks need a paid plan
    env = {e["key"]: e for e in blueprint["envVars"]}
    for key in ("CHROMA_PERSIST_DIR", "KNOWLEDGE_DOCS_DIR"):
        assert env[key]["value"].startswith(disk["mountPath"] + "/")
    assert env["PERSISTENT_DISK_PATH"]["value"] == disk["mountPath"]


def test_blueprint_never_contains_secret_values_and_prompts_for_them(blueprint):
    env = {e["key"]: e for e in blueprint["envVars"]}
    for key in ("GEMINI_API_KEY", "ADMIN_API_KEY", "CORS_ORIGINS"):
        assert env[key].get("sync") is False and "value" not in env[key]
    assert env["SECRET_KEY"].get("generateValue") is True
    assert env["FLASK_ENV"]["value"] == "production" and env["TRUST_PROXY"]["value"] == "true"


def test_every_blueprint_variable_is_read_by_the_app_and_documented(blueprint):
    source = (ROOT / "app" / "config.py").read_text() + (ROOT / "gunicorn.conf.py").read_text()
    example = (ROOT / ".env.example").read_text()
    for e in blueprint["envVars"]:
        if e["key"] in ("PYTHON_VERSION",):             # read by Render, not by the app
            continue
        assert f'"{e["key"]}"' in source or f"'{e['key']}'" in source, f"{e['key']} is not read by the app"
        assert re.search(rf"^{e['key']}=", example, re.M), f"{e['key']} missing from .env.example"


def test_blueprint_values_pass_the_apps_own_validation(blueprint, tmp_path):
    env = {e["key"]: e.get("value", "x" * 24) for e in blueprint["envVars"]}
    c = Config(env=env["FLASK_ENV"], secret_key=env["SECRET_KEY"], admin_api_key=env["ADMIN_API_KEY"],
               gemini_api_key="k", cors_origins=["https://my-frontend.onrender.com"],
               chat_model=env["GEMINI_CHAT_MODEL"], embedding_model=env["GEMINI_EMBEDDING_MODEL"],
               embedding_dimensions=int(env["EMBEDDING_DIMENSIONS"]), on_render=True,
               persistent_disk_path=env["PERSISTENT_DISK_PATH"], chroma_dir=Path(env["CHROMA_PERSIST_DIR"]),
               knowledge_dir=Path(env["KNOWLEDGE_DOCS_DIR"]))
    c.validate()
    assert c.production_check() == ([], [])


def test_requirements_are_runtime_only_and_dev_file_extends_them():
    runtime = (ROOT / "requirements.txt").read_text()
    assert "pytest" not in runtime
    assert "-r requirements.txt" in (ROOT / "requirements-dev.txt").read_text()
    for pkg in ("Flask", "flask-cors", "google-genai", "chromadb", "pypdf", "gunicorn", "python-dotenv"):
        assert re.search(rf"^{pkg}[<>=]", runtime, re.M | re.I), pkg


def test_dev_server_is_refused_outside_development():
    r = subprocess.run([sys.executable, "-c", "import runpy,sys; sys.argv=['wsgi.py']; "
                        "runpy.run_path('wsgi.py', run_name='__main__')"],
                       cwd=ROOT, capture_output=True, text=True, timeout=60,
                       env={"PATH": "/usr/bin:/bin", "FLASK_ENV": "production", "GEMINI_API_KEY": "k",
                            "SECRET_KEY": "x" * 32, "PYTHONPATH": str(ROOT)})
    # Either the app refuses at startup (missing real SDKs here) or wsgi refuses the dev server;
    # in no case may a server be running, and debug must never be on.
    assert r.returncode != 0
    assert "debug" not in r.stdout.lower()


# ------------------------------------------------------------------ GitHub hygiene
def test_secret_scanner_passes_on_the_project_and_the_gitignore_covers_secrets():
    from scripts import check_secrets
    assert check_secrets.scan() == []
    text = (ROOT / ".gitignore").read_text()
    for needle in (".env", "venv/", "node_modules/", "data/*", "*.pem"):
        assert needle in text
    assert "!.env.example" in text


# ------------------------------------------------------------------ post-deploy smoke script
def test_smoke_script_passes_against_a_live_server_and_fails_when_it_is_down(tmp_path, monkeypatch, capsys):
    import threading

    from werkzeug.serving import make_server

    from scripts import smoke_deployed

    st = build_stack(write_corpus(tmp_path / "kb"), tmp_path / "chroma")
    st.ingestion.ingest_directory()
    services = Services(st.gemini, st.embedder, st.store, st.processor, st.ingestion, st.rag)
    app = create_app(cfg(cors_origins=["https://app.example.com"], auto_ingest_on_start=False,
                         rate_limit_chat=0, rate_limit_admin=0), services=services)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    try:
        argv = ["smoke", "--url", url, "--origin", "https://app.example.com", "--admin-key", GOOD["admin_api_key"],
                "--known", "When is the support team available?", "--unknown", "Who painted the Mona Lisa?",
                "--state-file", str(tmp_path / "state.json"), "--phase", "before"]
        smoke_deployed.results.clear()
        monkeypatch.setattr(sys, "argv", argv)
        assert smoke_deployed.main() == 0, capsys.readouterr().out
        # CORS for an origin that is not configured must be reported as a failure
        smoke_deployed.results.clear()
        monkeypatch.setattr(sys, "argv", [*argv[:4], "https://other.example.com", *argv[5:-2]])
        assert smoke_deployed.main() == 1
        assert "CORS preflight allows your frontend origin" in capsys.readouterr().out
    finally:
        server.shutdown()
    smoke_deployed.results.clear()
    monkeypatch.setattr(sys, "argv", ["smoke", "--url", "http://127.0.0.1:1"])
    assert smoke_deployed.main() == 1
