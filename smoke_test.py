#!/usr/bin/env python3
"""Smoke test: boot both servers via start.sh, check /api/health and SPA."""
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
PORT = os.environ.get("PORT", "5173")
BACKEND_PORT = os.environ.get("BACKEND_PORT", "8200")


def wait_port(port, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                return True
        except OSError:
            time.sleep(0.5)
    return False


def main():
    env = dict(os.environ, PORT=PORT, BACKEND_PORT=BACKEND_PORT)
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
            print("FAIL: frontend did not bind", file=sys.stderr)
            return 1
        with urllib.request.urlopen(f"http://127.0.0.1:{BACKEND_PORT}/api/health", timeout=10) as r:
            body = json.loads(r.read())
            assert r.status == 200 and body["status"] == "ok", body
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/", timeout=10) as r:
            html = r.read().decode()
            assert "<div id=\"root\">" in html, "SPA not served"
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/health", timeout=10) as r:
            assert r.status == 200, "SPA proxy broken"
        print("SMOKE OK: health JSON + SPA served + proxy works")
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
