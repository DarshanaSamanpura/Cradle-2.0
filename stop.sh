#!/usr/bin/env bash
# Stop backend + frontend processes started by start.sh.
# Reads PIDs from .run/{backend,frontend}.pid.

ROOT="$(cd "$(dirname "$0")" && pwd)"

for proc in backend frontend; do
    pidfile="$ROOT/.run/${proc}.pid"
    label="Hipo Agent ${proc}"

    if [ ! -f "$pidfile" ]; then
        echo "${label}: no pidfile at $pidfile — nothing to stop"
        continue
    fi

    pid=$(cat "$pidfile")
    if ! kill -0 "$pid" 2>/dev/null; then
        echo "${label}: PID $pid not running — cleaning up stale pidfile"
        rm -f "$pidfile"
        continue
    fi

    echo "Stopping ${label} (PID $pid) ..."
    # SIGTERM first, give it 5s to drain, then SIGKILL.
    kill "$pid" 2>/dev/null || true
    for _ in 1 2 3 4 5; do
        kill -0 "$pid" 2>/dev/null || break
        sleep 1
    done
    if kill -0 "$pid" 2>/dev/null; then
        echo "  ${label}: still alive after SIGTERM, sending SIGKILL"
        kill -9 "$pid" 2>/dev/null || true
    fi
    rm -f "$pidfile"
done

echo "Done."
