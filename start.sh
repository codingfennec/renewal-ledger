#!/usr/bin/env bash
# Boot Renewal Ledger: FastAPI backend + single-port preview server (SPA + /api
# proxy) on 0.0.0.0. The preview server binds instantly so runtime health probes
# never race the SPA dev server; it proxies /api to uvicorn and retries briefly
# while the backend starts.
set -euo pipefail
cd "$(dirname "$0")"

export PORT="${PORT:-5173}"
export BACKEND_PORT="${BACKEND_PORT:-8200}"

# Force an absolute DB path inside the app. The hosting environment leaks a
# relative DB_PATH (./data/state.db) into child processes; resolved from the
# worktree root that path did not exist and the backend died at startup
# (regression: staged /api/health probe failed).
mkdir -p backend/data
export DB_PATH="$PWD/backend/data/ledger.db"

PY=backend/.venv/bin/python
if [ ! -x "$PY" ]; then
  python3 -m venv backend/.venv
  backend/.venv/bin/pip install -q -r backend/requirements.txt
fi

# Session signing secret: env var wins; otherwise persist a generated one so
# sessions survive restarts. Never committed (gitignored).
if [ -z "${SESSION_SECRET:-}" ]; then
  if [ -f backend/.session_secret ]; then
    SESSION_SECRET=$(cat backend/.session_secret)
  else
    SESSION_SECRET=$(openssl rand -hex 32)
    echo "$SESSION_SECRET" > backend/.session_secret
    chmod 600 backend/.session_secret
  fi
fi
export SESSION_SECRET

if [ ! -d frontend/node_modules ]; then
  (cd frontend && npm install --no-audit --no-fund --silent)
fi

"$PY" -m uvicorn main:app --app-dir backend --host 0.0.0.0 --port "$BACKEND_PORT" &
BACKEND_PID=$!
"$PY" backend/preview_server.py --port "$PORT" --backend-port "$BACKEND_PORT" &
PREVIEW_PID=$!
trap 'kill "$BACKEND_PID" "$PREVIEW_PID" 2>/dev/null || true' EXIT INT TERM

# Build the SPA the preview server serves as static files. A failed build must
# not take the API down with it; it is reported in the log and retried nowhere.
if ! (cd frontend && npm run build); then
  echo "[start] frontend build failed — serving API only" >&2
fi

wait