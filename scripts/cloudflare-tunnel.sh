#!/usr/bin/env bash
# Quick tunnel: Cloudflare → Vite (127.0.0.1:5173). QR için VITE_PUBLIC_ORIGIN senkronlar.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET="${TUNNEL_TARGET:-http://127.0.0.1:5173}"
LOG="${ROOT}/.cloudflared-quick.log"
ENV_FILE="${ROOT}/frontend/.env.local"
FRONTEND_PORT=5173

if command -v cloudflared >/dev/null 2>&1; then
  CLOUDFLARED="$(command -v cloudflared)"
elif [[ -x "${HOME}/.local/bin/cloudflared" ]]; then
  CLOUDFLARED="${HOME}/.local/bin/cloudflared"
else
  echo "cloudflared bulunamadı. Kurulum: https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/"
  exit 1
fi

if ! lsof -ti :"${FRONTEND_PORT}" >/dev/null 2>&1; then
  echo "Önce Vite çalışmalı (${TARGET}). Örnek: scripts/dev-up.sh veya frontend dizininde npm run dev"
  exit 1
fi

pkill -f "cloudflared tunnel --url ${TARGET}" 2>/dev/null || true
sleep 0.5

: > "${LOG}"
CF_ARGS=(tunnel --url "${TARGET}")
if [[ -n "${TUNNEL_PROTOCOL:-}" ]]; then
  CF_ARGS+=(--protocol "${TUNNEL_PROTOCOL}")
fi
nohup "${CLOUDFLARED}" "${CF_ARGS[@]}" >>"${LOG}" 2>&1 &
CF_PID=$!
disown "${CF_PID}" 2>/dev/null || true

TUNNEL_URL=""
REGISTERED=0
for _ in $(seq 1 45); do
  if [[ -z "${TUNNEL_URL}" ]]; then
    TUNNEL_URL="$(rg -o 'https://[a-z0-9-]+\.trycloudflare\.com' "${LOG}" 2>/dev/null | head -1 || true)"
  fi
  if rg -q 'Registered tunnel connection' "${LOG}" 2>/dev/null; then
    REGISTERED=1
  fi
  if [[ -n "${TUNNEL_URL}" && "${REGISTERED}" -eq 1 ]]; then
    break
  fi
  sleep 1
done

if [[ -z "${TUNNEL_URL}" || "${REGISTERED}" -eq 0 ]]; then
  echo "Tünel bağlantısı kurulamadı. Günlük:"
  tail -30 "${LOG}" || true
  kill "${CF_PID}" 2>/dev/null || true
  exit 1
fi

PREV_ORIGIN=""
if [[ -f "${ENV_FILE}" ]]; then
  PREV_ORIGIN="$(grep '^VITE_PUBLIC_ORIGIN=' "${ENV_FILE}" 2>/dev/null | head -1 | cut -d= -f2- || true)"
fi

python3 - "${ENV_FILE}" "${TUNNEL_URL}" <<'PY'
import sys
from pathlib import Path

path = Path(sys.argv[1])
url = sys.argv[2].rstrip("/")
lines: list[str] = []
if path.exists():
    lines = path.read_text().splitlines()
out: list[str] = []
seen = False
for line in lines:
    if line.startswith("VITE_PUBLIC_ORIGIN="):
        if not seen:
            out.append(f"VITE_PUBLIC_ORIGIN={url}")
            seen = True
        continue
    out.append(line)
if not seen:
    if out and out[-1].strip():
        out.append("")
    out.append(f"VITE_PUBLIC_ORIGIN={url}")
path.write_text("\n".join(out) + "\n")
PY

echo "Tünel: ${TUNNEL_URL}"
echo "cloudflared pid=${CF_PID}"
echo "Günlük: ${LOG}"

if [[ "${PREV_ORIGIN}" != "${TUNNEL_URL}" ]]; then
  echo "VITE_PUBLIC_ORIGIN güncellendi; Vite yeniden başlatılıyor…"
  VITE_PID="$(lsof -ti :"${FRONTEND_PORT}" 2>/dev/null | head -1 || true)"
  if [[ -n "${VITE_PID}" ]]; then
    kill "${VITE_PID}" 2>/dev/null || true
    sleep 1
  fi
  cd "${ROOT}/frontend"
  npm run dev -- --host 127.0.0.1 --port "${FRONTEND_PORT}" &
  sleep 2
fi

HTTP_CODE="000"
for _ in $(seq 1 12); do
  HTTP_CODE="$(curl -s -o /dev/null -w '%{http_code}' --max-time 25 "${TUNNEL_URL}/" || echo 000)"
  if [[ "${HTTP_CODE}" == "200" ]]; then
    break
  fi
  sleep 2
done
if [[ "${HTTP_CODE}" != "200" ]]; then
  echo "Uyarı: ${TUNNEL_URL}/ HTTP ${HTTP_CODE} (beklenen 200)."
  echo "cloudflared hâlâ çalışıyor mu kontrol edin: pgrep -fl cloudflared"
  echo "Günlük: tail -f ${LOG}"
else
  echo "Doğrulama: ${TUNNEL_URL}/ → HTTP ${HTTP_CODE}"
fi

echo ""
echo "Yönetici: http://127.0.0.1:${FRONTEND_PORT}"
echo "Telefon / QR: ${TUNNEL_URL}"