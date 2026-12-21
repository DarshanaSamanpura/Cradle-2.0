#!/usr/bin/env bash
# Start backend (uvicorn :8000) and frontend (Vite :5173) in the background.
# PIDs are written to .run/{backend,frontend}.pid so stop.sh can find them;
# logs go to .run/{backend,frontend}.log.
#
# Prereqs: `make install` (backend venv) and `cd frontend && npm install`.

set -e

ROOT="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$ROOT/.run"

# Resolve the Python interpreter — venv layout differs by OS.
if [ -x "$ROOT/backend/.venv/bin/python" ]; then
    PY="$ROOT/backend/.venv/bin/python"
elif [ -x "$ROOT/backend/.venv/Scripts/python.exe" ]; then
    PY="$ROOT/backend/.venv/Scripts/python.exe"
else
    echo "ERROR: backend venv not found. Run: make install"
    exit 1
fi

if [ ! -d "$ROOT/frontend/node_modules" ]; then
    echo "ERROR: frontend deps not installed."
    echo "Run: cd frontend && npm install"
    exit 1
fi

# Don't double-start — bail if either PID file still references a live process.
for proc in backend frontend; do
    pidfile="$ROOT/.run/${proc}.pid"
    if [ -f "$pidfile" ]; then
        pid=$(cat "$pidfile")
        if kill -0 "$pid" 2>/dev/null; then
            echo "ERROR: $proc already running (PID $pid). Run stop.sh first."
            exit 1
        fi
        rm -f "$pidfile"
    fi
done

echo "Starting Hipo Agent backend on http://localhost:8000 ..."
cd "$ROOT/backend"
nohup "$PY" -m uvicorn agent.server:app --reload --port 8000 \
    > "$ROOT/.run/backend.log" 2>&1 &
echo $! > "$ROOT/.run/backend.pid"

echo "Starting Hipo Agent frontend on http://localhost:5173 ..."
cd "$ROOT/frontend"
nohup npm run dev > "$ROOT/.run/frontend.log" 2>&1 &
echo $! > "$ROOT/.run/frontend.pid"

cd "$ROOT"
echo ""
echo "Backend  PID: $(cat .run/backend.pid)   log: .run/backend.log"
echo "Frontend PID: $(cat .run/frontend.pid)  log: .run/frontend.log"
echo ""
echo "To stop: ./stop.sh"
