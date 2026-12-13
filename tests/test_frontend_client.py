"""Runs frontend-integration/smoke.mjs (the browser API client) against a live Flask server over real HTTP."""
import shutil
import subprocess
import threading
from pathlib import Path

import pytest
from werkzeug.serving import make_server

from tests.test_http_api import ADMIN, ORIGIN, make_app

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is not installed")
def test_browser_client_against_live_flask_server(tmp_path):
    app, _ = make_app(tmp_path)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}"
        run = subprocess.run(["node", "smoke.mjs", url, ORIGIN, ADMIN["X-API-Key"]],
                             cwd=ROOT / "frontend-integration", capture_output=True, text=True, timeout=60)
    finally:
        server.shutdown()
    print(run.stdout)
    assert run.returncode == 0, run.stdout + run.stderr
    assert "FAIL" not in run.stdout and "All frontend-client checks passed" in run.stdout
