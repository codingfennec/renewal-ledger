"""Single-port preview server: built SPA + reverse proxy to the FastAPI backend.

Why this exists (regression: staging health probe failed twice):

1. The hosting environment launches ``start.sh`` and probes ``$PORT/api/health``
   almost immediately. Vite dev needs ~0.5s to bind, so the probe hit a dead
   port (connection refused). This server is pure stdlib and binds in <100ms.
2. ``/api`` requests retry the backend for a few seconds while uvicorn finishes
   starting, so ``/api/health`` answers 200 JSON even mid-startup.

It also replaces the Vite dev server in preview: ``frontend/dist`` is served
as static files with SPA fallback, so one process owns the public port.
"""
import argparse
import json
import mimetypes
import os
import sys
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

API_RETRY_SECONDS = 2.5  # how long /api waits for the backend to come up
HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailers", "transfer-encoding", "upgrade", "content-length",
}
METHODS = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE")


def _mime(path: str) -> str:
    if path.endswith(".js") or path.endswith(".mjs"):
        return "text/javascript"
    return mimetypes.guess_type(path)[0] or "application/octet-stream"


class PreviewHandler(BaseHTTPRequestHandler):
    server_version = "RenewalPreview/1.0"
    protocol_version = "HTTP/1.1"

    # --- plumbing -----------------------------------------------------------
    def log_message(self, fmt, *args):  # concise access log
        sys.stderr.write("[preview] %s %s\n" % (self.address_string(), fmt % args))

    def _send(self, status, body: bytes, content_type: str, head_only=False):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if not head_only:
            self.wfile.write(body)

    def _read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length else b""

    # --- routing ------------------------------------------------------------
    def _handle(self, method: str):
        if self.path.startswith("/api"):
            self._proxy_api(method)
        else:
            self._serve_static(method)

    def do_GET(self):
        self._handle("GET")

    def do_HEAD(self):
        self._handle("HEAD")

    def do_POST(self):
        self._handle("POST")

    def do_PUT(self):
        self._handle("PUT")

    def do_PATCH(self):
        self._handle("PATCH")

    def do_DELETE(self):
        self._handle("DELETE")

    # --- API proxy ----------------------------------------------------------
    def _proxy_api(self, method: str):
        body = self._read_body()
        target = self.backend + self.path
        headers = {"Accept": self.headers.get("Accept", "*/*")}
        for name in ("Content-Type", "Cookie"):
            if self.headers.get(name):
                headers[name] = self.headers[name]
        deadline = time.time() + API_RETRY_SECONDS
        while True:
            try:
                req = urllib.request.Request(target, data=body or None,
                                             method=method, headers=headers)
                with urllib.request.urlopen(req, timeout=10) as resp:
                    payload = resp.read()
                    ctype = resp.headers.get("Content-Type", "application/json")
                    self.send_response(resp.status)
                    self.send_header("Content-Type", ctype)
                    for name, value in resp.headers.items():
                        if name.lower() in ("set-cookie", "content-type"):
                            self.send_header(name, value)
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    if method != "HEAD":
                        self.wfile.write(payload)
                    return
            except urllib.error.HTTPError as exc:  # backend answered: forward it
                payload = exc.read()
                self.send_response(exc.code)
                self.send_header("Content-Type",
                                 exc.headers.get("Content-Type", "application/json"))
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                if method != "HEAD":
                    self.wfile.write(payload)
                return
            except (urllib.error.URLError, OSError, TimeoutError):
                if time.time() >= deadline:
                    payload = json.dumps(
                        {"detail": "backend unavailable"}).encode()
                    self._send(502, payload, "application/json", method == "HEAD")
                    return
                time.sleep(0.1)  # backend still starting; retry briefly

    # --- static SPA ---------------------------------------------------------
    def _serve_static(self, method: str):
        root = self.static_dir
        rel = urllib.request.pathname2url(self.path.split("?", 1)[0])
        candidate = os.path.normpath(os.path.join(root, rel.lstrip("/")))
        if not candidate.startswith(os.path.abspath(root)):
            candidate = os.path.join(root, "index.html")
        if not os.path.isfile(candidate):
            # SPA fallback: client-side routes resolve to index.html
            candidate = os.path.join(root, "index.html")
        if not os.path.isfile(candidate):
            payload = json.dumps({"detail": "SPA build pending"}).encode()
            self._send(503, payload, "application/json", method == "HEAD")
            return
        with open(candidate, "rb") as fh:
            payload = fh.read()
        self._send(200, payload, _mime(candidate), method == "HEAD")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", 5173)))
    parser.add_argument("--backend-port", type=int,
                        default=int(os.environ.get("BACKEND_PORT", 8200)))
    parser.add_argument("--static", default=os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend", "dist"))
    args = parser.parse_args()

    handler = PreviewHandler
    handler.backend = f"http://127.0.0.1:{args.backend_port}"
    handler.static_dir = os.path.abspath(args.static)
    server = ThreadingHTTPServer(("0.0.0.0", args.port), handler)
    print(f"[preview] serving {handler.static_dir} + /api -> {handler.backend} "
          f"on 0.0.0.0:{args.port}", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())