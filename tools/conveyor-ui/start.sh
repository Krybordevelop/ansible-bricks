#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
FRONTEND_DIR="${SCRIPT_DIR}/frontend"
HOST="${CONVEYOR_HOST:-127.0.0.1}"
PORT="${CONVEYOR_PORT:-8765}"

if [ ! -f "${FRONTEND_DIR}/dist/index.html" ]; then
  echo "[conveyor-ui] Building frontend bundle..."
  (cd "${FRONTEND_DIR}" && [ -d node_modules ] || npm install)
  (cd "${FRONTEND_DIR}" && npm run build)
fi

echo "[conveyor-ui] Starting Ansiblete Conveyor Debug UI at http://${HOST}:${PORT}"
echo "[conveyor-ui] SQLite DB: ${CONVEYOR_DB_PATH:-${REPO_ROOT}/.conveyor/state.db}"

exec python3 -m uvicorn app:app \
  --app-dir "${SCRIPT_DIR}/backend" \
  --host "${HOST}" \
  --port "${PORT}"
