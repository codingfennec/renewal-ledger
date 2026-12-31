#!/usr/bin/env python3
"""Smoke test: boot both servers via start.sh, check /api/health and SPA."""
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
PORT = os.environ.get("PORT", "5173")
BACKEND_PORT = os.environ.get("BACKEND_PORT", "8200")
DEMO_USER = "owner"
DEMO_PASSWORD = os.environ.get("DEMO_PASSWORD", "renewal-demo-2026")


def wait_port(port, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                return True
        except OSError:
            time.sleep(0.5)
    return False


def env_secret():
    return os.environ.get("SESSION_SECRET") or "smoke-test-session-secret"


def login(base, username, password):
    """Sign in and return a JSON-capable opener that keeps the session cookie."""
    import http.cookiejar
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    req = urllib.request.Request(
        f"{base}/api/auth/login",
        data=json.dumps({"username": username, "password": password}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with opener.open(req, timeout=10) as r:
        assert r.status == 200, f"login failed: {r.status}"
    return opener


def wait_spa(port, timeout=60):
    """Poll the SPA until the preview server serves the built index.html.

    The preview server binds instantly and serves frontend/dist as static
    files; the build finishes a few seconds later, so poll instead of failing.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as r:
                html = r.read().decode()
                if '<div id="root">' in html:
                    return True
        except OSError:
            pass
        time.sleep(0.5)
    return False


def main():
    env = dict(os.environ, PORT=PORT, BACKEND_PORT=BACKEND_PORT,
               SESSION_SECRET=env_secret(), DEMO_PASSWORD=DEMO_PASSWORD,
               # Regression: the hosting environment leaks a relative DB_PATH
               # into child processes; start.sh must force an absolute in-app
               # path or the backend dies at startup and the health probe fails.
               DB_PATH="./data/state.db")
    log = open(os.path.join(ROOT, "smoke.log"), "w")
    proc = subprocess.Popen(
        ["bash", os.path.join(ROOT, "start.sh")], env=env,
        stdout=log, stderr=log, start_new_session=True,
    )
    try:
        if not wait_port(BACKEND_PORT):
            print("FAIL: backend did not bind", file=sys.stderr)
            return 1
        if not wait_port(PORT):
            print("FAIL: preview server did not bind", file=sys.stderr)
            return 1
        with urllib.request.urlopen(f"http://127.0.0.1:{BACKEND_PORT}/api/health", timeout=10) as r:
            body = json.loads(r.read())
            assert r.status == 200 and body["status"] == "ok", body
        if not wait_spa(PORT):
            print("FAIL: SPA not served", file=sys.stderr)
            return 1
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/", timeout=10) as r:
            html = r.read().decode()
            assert "<div id=\"root\">" in html, "SPA not served"
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/health", timeout=10) as r:
            body = json.loads(r.read())
            assert r.status == 200 and body["status"] == "ok", "preview /api/health broken"
        api = login(f"http://127.0.0.1:{PORT}", DEMO_USER, DEMO_PASSWORD)
        with api.open(f"http://127.0.0.1:{PORT}/api/obligations", timeout=10) as r:
            rows = json.loads(r.read())
            assert isinstance(rows, list) and all("notice_date" in row for row in rows), rows[:1]
        with api.open(f"http://127.0.0.1:{PORT}/api/notice/ladder", timeout=10) as r:
            ladder = json.loads(r.read())
            assert {t["key"] for t in ladder["tiers"]} == {
                "overdue", "T-7", "T-30", "T-60", "scheduled",
            }, ladder
        with api.open(f"http://127.0.0.1:{PORT}/api/analytics/overview", timeout=10) as r:
            an = json.loads(r.read())
            assert len(an["density"]) == 12 and len(an["forecast"]["months"]) == 12, an
            assert {"risk", "completion"} <= set(an), an
        # unauthenticated data access must be rejected
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/obligations", timeout=10)
            print("FAIL: unauthenticated /api/obligations allowed", file=sys.stderr)
            return 1
        except urllib.error.HTTPError as e:
            assert e.code == 401, e.code
        print("SMOKE OK: health JSON + SPA + preview proxy + auth gate + notice fields + analytics overview")
        return 0
    finally:
        import signal as _s
        try:
            os.killpg(os.getpgid(proc.pid), _s.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), _s.SIGKILL)
            except ProcessLookupError:
                pass
        log.close()


if __name__ == "__main__":
    sys.exit(main())
