#!/usr/bin/env bash
# Boot Renewal Ledger: FastAPI backend + Vite SPA, both on 0.0.0.0.
set -euo pipefail
cd "$(dirname "$0")"

export PORT="${PORT:-5173}"
export BACKEND_PORT="${BACKEND_PORT:-8200}"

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
trap 'kill "$BACKEND_PID" 2>/dev/null || true' EXIT INT TERM

cd frontend
npm run dev -- --host 0.0.0.0 --port "$PORT"

