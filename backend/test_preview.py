"""Preview-server regressions: instant bind, /api proxy with startup retry,
static SPA serving with fallback, and the leaked-relative-DB_PATH scenario.

Bug class (staging run #65): the hosting environment leaks a relative
DB_PATH into child processes; the backend died at startup and the immediate
/api/health probe got connection refused / 500. start.sh now forces an
absolute DB path and preview_server.py binds instantly, retrying /api until
the backend is ready.
"""
import json
import os
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import preview_server


def _free_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _StubBackend(ThreadingHTTPServer):
    """Minimal backend stub; delay simulates uvicorn cold start."""
    delay = 0.0

    def __init__(self, port, delay=0.0):
        super().__init__(("127.0.0.1", port), _StubHandler)
        self.delay = delay


class _StubHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.server.delay:
            time.sleep(self.server.delay)
        payload = json.dumps({"status": "ok", "path": self.path}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Set-Cookie", "session=abc; Path=/")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def _start_preview(backend_port, static_dir):
    port = _free_port()
    handler = preview_server.PreviewHandler
    handler.backend = f"http://127.0.0.1:{backend_port}"
    handler.static_dir = static_dir
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return port, server


def test_proxy_forwards_json_and_cookies():
    backend = _StubBackend(_free_port())
    threading.Thread(target=backend.serve_forever, daemon=True).start()
    port, preview = _start_preview(backend.server_port, None)
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as r:
            body = json.loads(r.read())
            assert body["status"] == "ok"
            assert r.headers["Content-Type"].startswith("application/json")
            assert r.headers["Set-Cookie"] == "session=abc; Path=/"
    finally:
        preview.shutdown()
        backend.shutdown()


def test_retry_until_slow_backend_is_ready():
    """Backend answers after 0.6s (uvicorn cold start); preview must still 200."""
    backend = _StubBackend(_free_port(), delay=0.6)
    threading.Thread(target=backend.serve_forever, daemon=True).start()
    port, preview = _start_preview(backend.server_port, None)
    try:
        started = time.time()
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as r:
            assert r.status == 200
        assert time.time() - started >= 0.5  # actually waited for the backend
    finally:
        preview.shutdown()
        backend.shutdown()


def test_static_spa_with_fallback_and_pending_build():
    with tempfile.TemporaryDirectory() as dist:
        with open(os.path.join(dist, "index.html"), "w") as f:
            f.write('<div id="root"></div>')
        os.makedirs(os.path.join(dist, "assets"))
        with open(os.path.join(dist, "assets", "app.js"), "w") as f:
            f.write("console.log(1)")
        port, preview = _start_preview(_free_port(), dist)
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as r:
                assert '<div id="root">' in r.read().decode()
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/assets/app.js", timeout=5) as r:
                assert r.headers["Content-Type"].startswith("text/javascript")
            # client-side route falls back to index.html
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/timeline/x", timeout=5) as r:
                assert '<div id="root">' in r.read().decode()
        finally:
            preview.shutdown()
        # missing build -> 503, not a crash
        empty = tempfile.mkdtemp()
        port2, preview2 = _start_preview(_free_port(), empty)
        try:
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port2}/", timeout=5)
                raise AssertionError("expected 503 while build pending")
            except urllib.error.HTTPError as e:
                assert e.code == 503
        finally:
            preview2.shutdown()


def test_leaked_relative_db_path_still_boots_start_script():
    """start.sh must override an inherited relative DB_PATH (staging leak)."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    script = open(os.path.join(root, "start.sh")).read()
    assert 'export DB_PATH="$PWD/backend/data/ledger.db"' in script
    # and the app resolves DB_PATH defensively
    import testutil  # noqa: F401 — bootstraps SESSION_SECRET before main imports
    from main import _db_path
    old = os.environ.get("DB_PATH")
    os.environ["DB_PATH"] = "./data/leaked-path-check.db"
    try:
        resolved = _db_path()
        assert os.path.isabs(resolved), resolved
        assert os.path.isdir(os.path.dirname(os.path.abspath(resolved)))
    finally:
        if old is None:
            os.environ.pop("DB_PATH", None)
        else:
            os.environ["DB_PATH"] = old