# Cradle v2.4.0

> The cradle every HippoDb agent is born in.

Cradle is a starter kit for building **HippoDb agents** — Python agents with persistent
brain (HippoDb fabric), tool surface, role-driven persona, and a structured business
requirements document (`AGENT.md`) that Claude Code keeps in sync with code.

You declare what the agent **is** in `AGENT.md`. Claude Code grows it into a real,
runnable, test-green agent — a customer-support agent, a personal research
assistant, or whatever you need next.

**Documentation site:** <https://darshanasamanpura.github.io/Cradle-2.0/> ·
**License:** [Apache-2.0](LICENSE)

## Release notes

See [CHANGELOG.md](CHANGELOG.md) for what's new in this version and the full
version history. If you started
this project from an older Cradle release and want to catch up, see
[`docs/guides/UPGRADING-CRADLE.md`](docs/guides/UPGRADING-CRADLE.md) for
how to use these files to upgrade.

---

## 5-minute quickstart

**You need:** Node 20, `git`, and **Docker running** — the backend tests start
a throwaway PostgreSQL through it, and per-user mode needs PostgreSQL to run at
all. Python is not a prerequisite: `make install` installs `uv`, which downloads
Python 3.12 itself. No `make` (plain Windows)? Every target has a direct
command — see [Without make](#without-make).

```bash
# 1. Start a project from a released Cradle — a tag on main, never a branch —
#    as a fresh repository of its own (projects do not share Cradle's history).
git clone --depth 1 --branch v2.4.0 https://github.com/DarshanaSamanpura/Cradle-2.0.git my-agent
cd my-agent && rm -rf .git && git init

# 2. Install deps (uv is installed automatically if missing; creates backend/.venv).
make install                  # Windows cmd: install.bat

# 3. Run the wizard — per-user by default: fills backend/.env (with a random
#    JWT secret), role.py's PERSONA and AGENT.md §1, §7 and §10, and names
#    the Docker stacks after the agent.
make init

# 4. Check everything is green, then open the project in Claude Code.
#    The backend suite starts PostgreSQL containers: allow several minutes
#    (about 15 on Windows with Docker Desktop).
make check                    # Windows cmd: check.bat
```

### Without make

The docs name `make` targets. Where `make` is missing, run the command it wraps
from the repository root (`PY` = `backend/.venv/Scripts/python.exe` on Windows,
`backend/.venv/bin/python` elsewhere; the `-m scripts.…` ones run from `backend/`
with `../$PY` — shown here from the root as `cd backend && …`):

| Target | Command |
|---|---|
| `make install` | `install.bat` (Windows cmd) |
| `make init` | `$PY backend/scripts/init.py` |
| `make dev` | `start.bat` / `./start.sh` |
| `make test` | `cd backend && ../$PY -m pytest` |
| `make check` | `check.bat` (Windows cmd) |
| `make audit` | `$PY backend/scripts/audit_hardening.py` |
| `make audit-agent-md` | `$PY backend/scripts/audit_agent_md.py` |
| `make audit-decisions` / `fix-decisions` | `$PY backend/scripts/audit_decisions.py` / `fix_decisions.py` |
| `make register-functions` | `cd backend && ../$PY -m scripts.register_functions` |
| `make authz-grant EMAIL=… [TENANT=…] [GROUP=…] [CAPABILITIES=…]` | `cd backend && ../$PY -m scripts.authz_grant --email … [--tenant …] [--group …] [--capabilities …]` |
| `make org-import EMAIL=… TEMPLATE=…` | `cd backend && ../$PY -m scripts.org_import --email … --template …` |
| `make seed` | `$PY backend/scripts/seed_load.py` |
| `make hq-sync` / `hq-update` / `cr-pull` | `$PY backend/scripts/hq_report.py` / `… --update` / `… --pull-crs` |
| `make docker-up` / `docker-down` | `docker compose up -d --build` / `docker compose down` |

### Running the dev servers

```bash
# Windows:
start.bat       # boots backend (:8000) + frontend (:5173) in two windows
stop.bat        # kills whatever's listening on those ports

# Linux / macOS:
./start.sh      # backgrounds both; PIDs + logs land in .run/
./stop.sh       # SIGTERMs them by PID, SIGKILL after 5s if needed
```

Both backend and frontend run with hot-reload, so edits land immediately.
Logs are in `.run/{backend,frontend}.log` on Unix; in the spawned terminal
windows on Windows. `make dev` is the foreground equivalent if you prefer.

When Claude Code starts, it reads `AGENT.md`'s `brd_status` field and
detects this is a fresh agent. It will **not** jump to writing code.
Instead it opens an interview:

> *"I see this is a fresh Hipo Agent. Before I touch any code I'd
> like to understand what you're building. Tell me in one sentence:
> what is this agent, and who is it for?"*

The conversation drifts through identity, users, domain, capabilities,
memory model, compliance limits, integrations, and Phase 1 scope —
30–60 minutes for a typical agent. Once the picture is coherent, Claude
proposes a **lock**: it writes the agreed BRD into `AGENT.md` (every
section, all 15 of them) and commits it with a `Lock BRD` message.

After the lock, every code change updates AGENT.md in lockstep. The
git history of AGENT.md becomes a free narrative changelog of why your
agent is what it is.

### After the BRD is locked: the first administrator and the chart

In per-user mode nobody may administer anything until you appoint someone.
Register in the app, then:

```bash
make authz-grant EMAIL=you@example.com            # the first administrator
#   several client organisations? once per tenant: TENANT="Garage A"; they invite the rest
make org-import EMAIL=you@example.com TEMPLATE=<key>  # the starting org chart, once
```

The development plan Claude Code writes takes it from there — role groups,
agent seats, the models, the screens (`docs/templates/development-plan-template.md`).

## Deploying

One Linux server with Docker, a PostgreSQL 15+ database with the pgvector extension, which you manage (a managed
instance is easiest), and DNS for your domain pointing at the server.

```bash
cp backend/.env.example backend/.env
# In backend/.env set at least:
#   APP_ENV=PROD  FABRIC_STRATEGY=per-user  APP_DB_URL=postgresql://…
#   JWT_SECRET=<python -c "import secrets; print(secrets.token_hex(32))">
#   HIPPODB_URL / HIPPODB_API_KEY, the LLM provider key and the models (AGENT.md §7)
#   AUDIT_RETENTION_DAYS from AGENT.md §10
DOMAIN=agent.example.com docker compose up -d --build
docker compose ps                                  # backend healthy = database reachable

# Once, after registering in the app:
docker compose exec backend python -m scripts.authz_grant --email you@example.com
docker compose exec backend python -m scripts.org_import --email you@example.com --template <key>
```

`docker-compose.yml` runs Caddy (automatic TLS on 80/443), the frontend, the
backend (two workers; `WEB_CONCURRENCY` changes it) and Redis for the event bus;
only Caddy publishes ports. The backend refuses to start outside `APP_ENV=LOCAL`
with the placeholder JWT secret, and its health check (`/api/health/ready`)
fails while the database does not answer. Size the database pool with
`APP_DB_POOL_SIZE` (concurrent requests + `SEAT_WORKERS` + 2). Kubernetes is not
supported yet (`k8s/README.md`).

## What's in this repo

Cradle's top-level layout: backend, frontend, k8s, docs as siblings. The
agent lives **inside the backend**.

```
my-agent/
├── CLAUDE.md          ← AI-facing: how HippoDb agents work, locked decisions, BRD workflow
├── AGENT.md           ← The Business Requirements Document. Source of truth.
├── STARTER.md         ← Human-facing: where to customize what
├── README.md          ← This file
├── Makefile           ← install / init / dev / test / seed / docker
├── docker-compose.yml ← Local stack (Phase 6)
│
├── .claude/
│   └── commands/      ← Slash commands: /frontend-component, /frontend-debug,
│                          /frontend-refactor, /frontend-review
│
├── backend/           ← Python — agent + supporting code
│   ├── agent/         ←   role, tools, seed, server (the agent itself)
│   ├── scripts/       ←   init wizard, seed loader
│   ├── tests/         ←   80% coverage gate enforced here
│   ├── pyproject.toml
│   └── .env.example
│
├── frontend/          ← Vite + React + Tailwind chat UI
│   ├── src/
│   │   └── components/ui/  ← 21 shared primitives (Button, Input, Dialog, …)
│   └── .claude/workflows/  ← Playbook workflows for features, bugs, PRs, perf
│
├── dev_tools/         ← Standalone dev tooling, not part of the shipped agent
│   └── hippo-ui/      ←   Visual browser for the HippoDb memory fabric
│
├── k8s/               ← Kubernetes manifests
└── docs/              ← HippoDb explainer, prompt cookbook, anti-patterns
```

## The Cradle workflow

1. **Declare the agent** in `AGENT.md` — identity, purpose, capabilities, architecture.
2. **Open Claude Code.** It reads `CLAUDE.md` (platform rules) + `AGENT.md` (your spec)
   and walks you through the 🔴 Open Questions.
3. **Code follows the doc.** When you change behavior, `AGENT.md` updates first; the
   code change ships in the same commit.
4. **80% coverage is mandatory.** `make test` fails under 80% on agent code. No
   exceptions. (Frontend has its own threshold — see `frontend/`.)
5. **Static analysis is a per-sub-task gate.** Every modified file runs through
   ruff → mypy → bandit (Python) or tsc → eslint (TypeScript) before tests are written.
6. **Harden before first ship.** At the end of Phase 1, run `make audit` — it checks
   eleven platform mandates including chat-stream wiring, auth coverage, LLM routing,
   dependency CVEs and the authorization invariants. Fix all failures before `make dev`.
7. **If you lose the code, AGENT.md lets you rebuild it.** Tier-2 reconstruction:
   structure and intent are recoverable; prompt strings are functionally equivalent
   but not character-identical.

## Client requests

Once a BRD is locked, a client-approved change to it (a **Client Request**,
raised through Luthen Analyst and forwarded by Luthen HQ once accepted)
arrives via `make cr-pull` into `docs/client-requests/`, ready for Claude
Code to intake. See `docs/protocols/CLIENT-REQUEST-INTAKE.md` for the procedure and
`docs/reference/CLIENT-REQUESTS.md` for the register grammar and tag rules.

## Why a BRD?

Most agents fail because their purpose is implicit. AGENT.md forces clarity early
and stays the source of truth as the agent evolves. Git history of AGENT.md
becomes a free narrative changelog of why the agent is what it is.

## Where to read more

- **[`docs/cradle-overview.html`](./docs/cradle-overview.html)** — single-page visual reference for the whole platform (`xdg-open docs/cradle-overview.html`)
- **[`STARTER.md`](./STARTER.md)** — repo structure tour + customization map
- **[`CLAUDE.md`](./CLAUDE.md)** — what AI assistants need to know about HippoDb agents (locked decisions, BRD workflow, anti-patterns)
- **[`AGENT.md`](./AGENT.md)** — *your* agent's BRD; the file you'll edit most
- **[`docs/reference/HIPPODB.md`](./docs/reference/HIPPODB.md)** — fabric / seed / concepts primer
- **[`docs/guides/PROMPT-COOKBOOK.md`](./docs/guides/PROMPT-COOKBOOK.md)** — Claude Code recipes for common tasks
- **[`docs/protocols/LLM-ROUTING.md`](./docs/protocols/LLM-ROUTING.md)** — multi-model routing setup and `.env` configuration
- **[`docs/reference/STATIC-ANALYSIS-OVERVIEW.md`](./docs/reference/STATIC-ANALYSIS-OVERVIEW.md)** — SAST + SCA pipeline explained
- **[`docs/protocols/HARDENING-TASKS.md`](./docs/protocols/HARDENING-TASKS.md)** — all 11 platform hardening mandates checked by `make audit`
- **[`docs/guides/VOICE-FEATURES.md`](./docs/guides/VOICE-FEATURES.md)** — developer's guide to xAI/Grok voice APIs (Voice Agent, TTS, STT, Ephemeral Tokens) and which one to use for a spoken-interface feature
- **[`dev_tools/README.md`](./dev_tools/README.md)** — standalone developer tooling index (currently: `hippo-ui`, a visual browser for the HippoDb memory fabric)

## The book

*Architecting AI-Native Business Applications with Cradle 2* by Darshana Samanpura
explains this architecture end to end, using **[Garage Desk](https://github.com/DarshanaSamanpura/garage-desk)**
— the sample application built with Cradle — as its running example.
[Download the PDF](https://darshanasamanpura.github.io/Cradle-2.0/assets/cradle-2-architecture.pdf)
(free, 329 pages) or read about it on the [book page](https://darshanasamanpura.github.io/Cradle-2.0/book/).

## License

Cradle 2.0 is licensed under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE).
