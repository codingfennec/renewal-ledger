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

if [ ! -d frontend/node_modules ]; then
  (cd frontend && npm install --no-audit --no-fund --silent)
fi

"$PY" -m uvicorn main:app --app-dir backend --host 0.0.0.0 --port "$BACKEND_PORT" &
BACKEND_PID=$!
trap 'kill "$BACKEND_PID" 2>/dev/null || true' EXIT INT TERM

cd frontend
npm run dev -- --host 0.0.0.0 --port "$PORT"

