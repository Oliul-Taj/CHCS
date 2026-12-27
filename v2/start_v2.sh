#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "Starting CHCS v2 Backend (FastAPI on :8000)..."
(cd "$ROOT_DIR/backend" && .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000) &
BACK_PID=$!

echo "Starting CHCS v2 Frontend (Vite 3D UI on :5173)..."
(cd "$ROOT_DIR/frontend" && npm run dev -- --host 127.0.0.1 --port 5173) &
FRONT_PID=$!

cleanup() {
  echo "Shutting down CHCS v2..."
  kill "$BACK_PID" "$FRONT_PID" 2>/dev/null || true
}
trap cleanup SIGINT SIGTERM EXIT

echo ""
echo "=========================================================="
echo "  CHCS v2 Commercial Platform is running!"
echo "  Frontend (3D UI):   http://127.0.0.1:5173"
echo "  Backend API Docs:   http://127.0.0.1:8000/api/v1/docs"
echo "  FHIR R4 Metadata:   http://127.0.0.1:8000/api/v1/fhir/r4/metadata"
echo "  Sandbox Password:   ChcsV2!2026"
echo "=========================================================="
wait
