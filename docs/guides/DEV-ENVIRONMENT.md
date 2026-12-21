# DEV-ENVIRONMENT.md — Running the agent locally

Two ways to run the agent during development:

| Mode | Command | Best for |
|---|---|---|
| **Native** | `make dev` | Fast iteration on the host OS |
| **Docker** | `make docker-dev-up` | Linux-parity testing before deployment |

Use native for day-to-day coding. Switch to Docker before pushing — it catches OS-specific failures (binary incompatibilities, path and permission differences) that are invisible on Windows, and it is the only one of the two that brings up PostgreSQL for you: the Docker stack runs its own PostgreSQL 17 with pgvector (`pgvector/pgvector:pg17`), while a native run expects `APP_DB_URL` to point somewhere you have already provisioned. Only per-user agents need one either way.

---

## Prerequisites

- **Both modes:** `make`, `uv` (auto-installed by `make install`)
- **Native only:** Python 3.12, Node 20
- **Docker only:** [Docker Desktop](https://www.docker.com/products/docker-desktop/)

---

## First-time setup

```bash
# 1. Install all dependencies
make install

# 2. Create your environment file
cp backend/.env.example backend/.env
# Edit backend/.env — fill in AGENT_NAME, ANTHROPIC_API_KEY, etc.

# 3. Run the init wizard (fills remaining fields in .env and AGENT.md)
make init
```

---

## Native mode — `make dev`

```bash
make dev
```

Starts both servers concurrently:
- Backend (uvicorn + reload): `http://localhost:8000`
- Frontend (Vite + HMR): `http://localhost:5173`

Open `http://localhost:5173` in your browser.

To run them separately:

```bash
make backend-dev    # backend only  — :8000
make frontend-dev   # frontend only — :5173
```

Stop with `Ctrl-C`.

---

## Docker mode — Linux-parity dev stack

Runs the same Debian/glibc base image used on Google Cloud. Source code is
bind-mounted from your machine so edits are reflected immediately — no rebuild needed.

```bash
# Start (detached)
make docker-dev-up

# View logs
docker compose -f docker-compose.dev.yml logs -f

# Stop
make docker-dev-down
```

Or without make:

```bash
docker compose -f docker-compose.dev.yml up --build   # first run, or after dep changes
docker compose -f docker-compose.dev.yml up -d        # subsequent runs
docker compose -f docker-compose.dev.yml down
```

Open `http://localhost:5173` in your browser. The backend is also reachable directly
at `http://localhost:8000` for API testing.

### How hot reload works in Docker

| Layer | Trigger | Mechanism |
|---|---|---|
| Backend Python | Save any file in `backend/agent/` | uvicorn `--reload` inside the container |
| Frontend TS/React | Save any file in `frontend/src/` | Vite HMR pushed to the browser |
| Dependencies | Edit `pyproject.toml` or `package.json` | Rebuild required: `docker compose -f docker-compose.dev.yml up --build` |

### First run is slow

Docker pulls base images and installs all dependencies on the first `up --build`.
Subsequent starts reuse the cached image and are fast.

---

## Running tests

```bash
make test       # backend test suite (must stay ≥ 80% coverage)
make test-cov   # same, then open HTML coverage report
make lint       # ruff
make typecheck  # mypy
```

Tests always run natively against the local venv — there is no separate Docker test target.

---

## Troubleshooting

### Agent just echoes your message back ("ECHO: ...")

The backend is on `EchoHandler`: no LLM provider key is set in `backend/.env`, or
`hippodb-agent-sdk` is not importable (the startup log says which). With a key set and
HippoDb unreachable, chat answers with an error or "taking longer than expected"
instead — check HippoDb as below.

Check `HIPPODB_URL` and `HIPPODB_API_KEY` in `backend/.env` — the engine must be
reachable, and the hosted engine refuses every call without a key (HTTP 401):

```bash
# Quick connectivity check: 200 = OK, 401 = missing or wrong key, 000 = unreachable
curl -s -o /dev/null -w "%{http_code}\n" \
  -H "Authorization: Bearer $(grep '^HIPPODB_API_KEY=' backend/.env | cut -d= -f2)" \
  "$(grep '^HIPPODB_URL=' backend/.env | cut -d= -f2)/health"
```

No key yet? Email [dev@behaviol.com](mailto:dev@behaviol.com) for one.

If HippoDb is intentionally not running (early dev / EchoHandler-only testing),
the echo behaviour is expected — the agent still works end-to-end for UI testing.

---

## Useful commands

```bash
make help                                            # list all targets
docker compose -f docker-compose.dev.yml logs -f backend   # backend logs only
docker compose -f docker-compose.dev.yml logs -f frontend  # frontend logs only
make clean                                           # remove caches and coverage artifacts
```
