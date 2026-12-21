# syntax=docker/dockerfile:1.6
#
# Cradle agent backend — FastAPI, the agent module and its operational scripts.
#
# Dependencies come from uv.lock, so the image runs exactly what pyproject.toml
# pins — hippodb-agent-sdk included — and never drifts from it (the previous
# hand-kept package list had fallen behind: an old SDK pin, no psycopg, redis
# or CEL). The scripts ship too: server.py imports scripts.seed_load, and an
# operator runs the first-administrator and org-import scripts inside the
# running container:
#
#   docker compose exec backend python -m scripts.authz_grant --email you@x.com
#   docker compose exec backend python -m scripts.org_import --email you@x.com --template <key>

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /usr/local/bin/uv

WORKDIR /app

# Dependencies first, from the lockfile, so this layer caches until they change.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project

# Source last — only this layer invalidates on code edits.
COPY agent/ ./agent/
COPY scripts/ ./scripts/

# Run unprivileged; the app writes only its logs.
RUN useradd --system --uid 10001 --home-dir /app app \
    && mkdir -p /app/logs \
    && chown -R app:app /app/logs
USER app

EXPOSE 8000

# One worker by default. More workers (WEB_CONCURRENCY) or more replicas need
# EVENT_BUS=redis, which docker-compose.yml sets: the in-memory bus is
# single-process.
CMD ["uvicorn", "agent.server:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
