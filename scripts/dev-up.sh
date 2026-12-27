#!/usr/bin/env bash
# Tek backend + tek frontend. Geliştirmede tek tarayıcı sekmesi kullan.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_PORT=8000
FRONTEND_PORT=5173

free_port() {
  local port=$1
  local pids
  pids="$(lsof -ti :"${port}" 2>/dev/null || true)"
  if [[ -n "${pids}" ]]; then
    echo "Port ${port} temizleniyor (${pids})"
    kill ${pids} 2>/dev/null || true
    sleep 0.5
    pids="$(lsof -ti :"${port}" 2>/dev/null || true)"
    if [[ -n "${pids}" ]]; then
      kill -9 ${pids} 2>/dev/null || true
    fi
  fi
}

free_port "${BACKEND_PORT}"
free_port "${FRONTEND_PORT}"

export WORKER_IDLE_SECONDS="${WORKER_IDLE_SECONDS:-60}"
# İşlem/ASR testi: WORKER_ENABLED=true veya backend/.env içinde ayarla.

cd "${ROOT}/backend"
./venv/bin/uvicorn main:app \
  --reload \
  --reload-dir api \
  --reload-dir core \
  --reload-dir services \
  --reload-dir workers \
  --reload-dir repositories \
  --reload-dir schemas \
  --host 127.0.0.1 \
  --port "${BACKEND_PORT}" &
BACKEND_PID=$!

cd "${ROOT}/frontend"
npm run dev -- --host 127.0.0.1 --port "${FRONTEND_PORT}" &
FRONTEND_PID=$!

trap 'kill ${BACKEND_PID} ${FRONTEND_PID} 2>/dev/null' EXIT INT TERM

echo ""
echo "CallLens (tek süreç)"
echo "  Backend:  http://127.0.0.1:${BACKEND_PORT}"
echo "  Frontend: http://127.0.0.1:${FRONTEND_PORT}"
echo "  Worker idle: ${WORKER_IDLE_SECONDS}s (WORKER_ENABLED=${WORKER_ENABLED:-true})"
echo "  Tarayıcıda mümkünse tek sekme açık tut."
echo "Durdurmak için Ctrl+C"
echo ""

wait