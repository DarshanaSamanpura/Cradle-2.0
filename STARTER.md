# STARTER.md — your tour of this repo

Welcome. This is the human-facing tour of a Cradle agent. If you want to
know "where does X live, where do I customize Y," this is the file.

For the AI-facing platform rules, see `CLAUDE.md`.
For your agent's specific requirements, see `AGENT.md`.

## The big picture

Cradle's top-level layout: separate folders for backend, frontend, k8s,
docs. The agent lives **inside the backend**.

```
my-agent/
│
├── AGENT.md           ⭐ The BRD. Source of truth for what your agent IS.
├── CLAUDE.md             AI-facing platform rules.
├── README.md             5-min quickstart.
├── STARTER.md            This file.
├── Makefile              install / init / dev / test / seed / docker
├── docker-compose.yml    Local stack (Phase 6)
│
├── backend/                    ⭐ Python. The agent + everything that supports it.
│   ├── Dockerfile
│   ├── pyproject.toml          Python config + 80% coverage gate
│   ├── .env.example            Backend environment variables
│   ├── agent/
│   │   ├── role.py             Persona / system prompt   (DERIVED FROM AGENT §1, §2, §15)
│   │   ├── seed/
│   │   │   ├── concepts.py     Domain concepts            (DERIVED FROM §4)
│   │   │   └── ...             bridges.py, intents.py as you grow
│   │   ├── tools.py            Custom tools               (DERIVED FROM §5)
│   │   └── server.py           FastAPI app                (DERIVED FROM §8)
│   ├── scripts/
│   │   ├── init.py             `make init` wizard
│   │   └── seed_load.py        Idempotent fabric seeder
│   └── tests/                  ≥80% coverage on agent/ — enforced by `make test`
│
├── frontend/                   Vite + React + TS + Tailwind chat UI
│   ├── Dockerfile
│   ├── package.json
│   └── src/
│
├── k8s/                        Kubernetes manifests
│   ├── README.md
│   └── dev/
│
└── docs/                       HippoDb explainer, prompt cookbook, anti-patterns
```

## The customization map

When the BRD changes, code follows. Here's the map.

| If you change AGENT.md §… | …also update |
|---|---|
| §1 Identity                | `backend/agent/role.py` PERSONA, `backend/.env` AGENT_NAME |
| §2 Purpose                 | `backend/agent/role.py` (one_line, persona) |
| §4 Domain knowledge        | `backend/agent/seed/concepts.py` and friends |
| §5 Capabilities (tools)    | `backend/agent/toolkits/<domain>.py`, registered via `backend/agent/tools.py` |
| §7 Architecture            | usually `make init` reruns; manual edits to `backend/agent/server.py` |
| §8 Interfaces              | `backend/agent/routes/<domain>_routes.py`, included from `backend/agent/server.py` |
| §10 Compliance             | tool-level pre-handlers, audit middleware in backend/ |
| §11 Integrations           | new modules under `backend/agent/integrations/` (create as needed) |
| §15 Anti-patterns          | `CLAUDE.md` if platform-wide; otherwise agent-local |

Claude Code maintains this mapping when you talk to it. You shouldn't have
to remember it.

## Daily commands (run from repo root)

```bash
make install       # Create backend venv with uv; install all deps. Once after clone.
make init          # First-time setup wizard (per-user by default). Fills backend/.env — with a random
                   # JWT secret — and AGENT.md §1, §7, §10 audit retention.
make dev           # Backend on :8000, frontend on :5173. (Windows: start.bat)
make backend-dev   # Backend only.
make frontend-dev  # Frontend only.
make check         # Every gate before a commit: lint, types, security, frontend, tests, audit (cmd: check.bat).
make test          # Backend test suite. Fails if agent/ coverage < 80%.
make test-cov      # Same, then point at backend/htmlcov/index.html.
make seed          # Idempotently load AGENT.md §4 concepts into HippoDb.
make lint          # ruff over backend.
make typecheck     # mypy on backend/agent/.
make docker-up     # Local HippoDb + ES + embedding stack.
make hq-sync       # Report DEVELOPMENT_PLAN.md status to Luthen HQ. No-op without LUTHEN_HQ_KEY.
make cr-pull       # Pull pending Client Request files from Luthen HQ into docs/client-requests/.
make register-functions  # Regenerate backend/agent/authz/registry.json after adding a capability.
make authz-grant EMAIL=you@example.com  # Per-user mode: appoint the first administrator.
make org-import EMAIL=you@example.com TEMPLATE=<key>  # Import the starting org chart once; bind its groups.
```

## Authorization

In per-user mode, every service function and tool is a **capability** the
framework authorizes, audits and administers — see
`docs/reference/AUTHORIZATION.md`, and `docs/protocols/DEVELOPMENT-PLAN.md` → "From BRD to
authorization" for how a client's BRD becomes groups and restrictions. After a
fresh setup, appoint the first administrator with
`make authz-grant EMAIL=you@example.com`; nobody holds the admin capabilities
until then, by design.

## Client requests

A **Client Request** is a client-approved change to your locked BRD,
raised through Luthen Analyst and forwarded by Luthen HQ once accepted.
`make cr-pull` fetches any pending one into `docs/client-requests/`,
already numbered (`CR-NNN`) — Claude Code takes it from there per
`docs/protocols/CLIENT-REQUEST-INTAKE.md`. The register grammar and tag rules it
depends on are in `docs/reference/CLIENT-REQUESTS.md`.

**Checking the Luthen HQ sync before it sends anything:**
```bash
python backend/scripts/hq_report.py --dry-run    # prints the payload, sends nothing
```

**Running a single test** (bypasses the 80% coverage gate `make test` enforces):
```bash
# Windows:
backend/.venv/Scripts/python.exe -m pytest backend/tests/test_chat.py -v
backend/.venv/Scripts/python.exe -m pytest backend/tests/test_chat.py::test_stream_chunks -v

# Linux/macOS:
backend/.venv/bin/python -m pytest backend/tests/test_chat.py::test_stream_chunks -v

# Frontend (Vitest):
cd frontend && npx vitest run tests/Chat.test.tsx
```

**Adding packages:**
```bash
# Production dep (tracked in pyproject.toml, reproduced in production):
cd backend && uv add <package>

# Dev / test tool (installed locally only, not tracked):
uv pip install <package>
```

## What "80% coverage on agent/" means in practice

- Hard gate. `make test` exits non-zero if `backend/agent/` coverage < 80%.
- **Docker must be running.** The app database is PostgreSQL (v2.0.0 onward), so the
  tests covering it start a throwaway `pgvector/pgvector:pg17` container. Without Docker the
  suite fails naming it as the missing prerequisite — deliberately, rather than skipping
  those tests, because a skip would leave the whole auth surface untested while the run
  still looked green.
- Applies to `backend/agent/` only. `tests/`, `scripts/`, `frontend/` are not measured here.
- New code without new tests will trip the gate. This is intentional.
- See `backend/tests/` for the patterns: `test_role.py`, `test_seed.py`, `test_tools.py`,
  `test_server.py`. Copy these patterns when adding new modules.

## Where to ask Claude Code

- "Walk me through `AGENT.md`. Ask me about every 🔴 Open Question."
- "Add tool `X` that does `Y`. Update §5 first, then code, then tests."
- "Audit drift between `backend/agent/` and `AGENT.md`."
- "Promote single-fabric → per-user-fabric. Show me the diff plan first."
- More in [`docs/guides/PROMPT-COOKBOOK.md`](./docs/guides/PROMPT-COOKBOOK.md).
