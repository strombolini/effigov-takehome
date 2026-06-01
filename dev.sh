#!/usr/bin/env bash
# Effigov one-command dev launcher.
# Boots livekit-server --dev, FastAPI backend, LiveKit agent, and Next.js frontend.
set -u
cd "$(dirname "$0")"

if [ -f .env ]; then set -a; . ./.env; set +a; fi

export PATH="$HOME/.local/bin:$PATH"

mkdir -p .logs

cleanup() {
  echo
  echo "[effigov] shutting down..."
  for pid in $LK_PID $BE_PID $AG_PID $FE_PID; do
    [ -n "${pid:-}" ] && kill "$pid" 2>/dev/null || true
  done
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "[effigov] starting livekit-server --dev"
livekit-server --dev --bind 0.0.0.0 >.logs/livekit.log 2>&1 &
LK_PID=$!

echo "[effigov] starting backend on :8000"
(cd backend && uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload) >.logs/backend.log 2>&1 &
BE_PID=$!

sleep 2

echo "[effigov] starting voice agent (LiveKit dev mode)"
(cd agent && uv run python agent.py dev) >.logs/agent.log 2>&1 &
AG_PID=$!

echo "[effigov] starting frontend on :3000"
(cd frontend && npm run dev) >.logs/frontend.log 2>&1 &
FE_PID=$!

echo
echo "[effigov] all services running. Dashboard: http://localhost:3000"
echo "  - livekit:  ws://localhost:7880  (logs: .logs/livekit.log)"
echo "  - backend:  http://localhost:8000 (logs: .logs/backend.log)"
echo "  - agent:    (logs: .logs/agent.log)"
echo "  - frontend: http://localhost:3000 (logs: .logs/frontend.log)"
echo
echo "Press Ctrl-C to stop."

wait
