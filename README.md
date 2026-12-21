# Cradle 2.0

**Build governed business applications with AI coding agents — and run people and AI
agents as one organisation.**

[Documentation](https://darshanasamanpura.github.io/Cradle-2.0/) ·
[The book (free PDF)](https://darshanasamanpura.github.io/Cradle-2.0/book/) ·
[Sample app: Garage Desk](https://github.com/DarshanaSamanpura/garage-desk) ·
[Changelog](CHANGELOG.md) ·
License: [Apache-2.0](LICENSE)

Current release: **v2.4.0**

---

## What is Cradle?

Cradle is a **project template**. You start a new application from it, describe what the
application must do, and an AI coding agent ([Claude Code](https://claude.com/claude-code))
builds it — inside an architecture that the template enforces, not one the agent invents
as it goes.

It solves two problems:

1. **AI-written code drifts.** An AI coding agent forgets between sessions, fills gaps
   with guesses and optimises for the request in front of it. Cradle gives it a written
   specification (`AGENT.md`), rules it must follow (`CLAUDE.md`), and gates it must pass
   — tests, static analysis and automated audits — so the application stays coherent as
   it grows.
2. **AI agents need to work inside a business, safely.** In an application built with
   Cradle, AI agents hold seats on the organisation chart beside people. They act only
   through the same permission checks as people, ask for approval when their limits say
   so, and remember what they learn.

## What you get

| | |
|---|---|
| **Requirements first** | `AGENT.md` is the application's specification (15 sections). Claude Code interviews you to fill it in, and every later change updates the spec and the code in one commit. |
| **One gate for every action** | Every capability is declared with `@requires(...)` and a risk class. People and agents both go through the service layer, which is the single place permissions are checked. |
| **Multi-tenant by design** | Companies, groups, and column- and row-level restrictions, so each person sees only their part. |
| **AI agents as employees** | Agent seats on the org chart, delegation and limits, an approvals inbox, and work that moves between seats through business events. |
| **Memory that learns** | Each agent's memory is a [HippoDb](docs/reference/HIPPODB.md) fabric — an associative memory engine — reached through the `hippodb-agent-sdk` package. |
| **A working web app** | FastAPI backend, React 19 + Vite + Tailwind frontend with login, chat (AG-UI protocol), a Screen Assistant, and 23 UI building blocks for your own screens. |
| **Quality gates** | 80% backend test coverage is enforced; ruff, mypy, bandit, tsc and eslint run on every change; `make audit` checks 11 platform hardening rules. |
| **Any model** | Any model LiteLLM supports (Anthropic, OpenAI, Google, xAI, Mistral, Ollama, …), with optional per-message routing between models. |

## How a project is built

```
 make init  →  interview  →  lock the spec  →  plan  →  build, task by task  →  harden  →  deploy
 (wizard)     (Claude Code     (AGENT.md        (signed     (code + tests +       (make audit)
              asks, you         agreed and       off by      static analysis,
              answer)           committed)       you)        one commit each)
```

When you open a fresh project in Claude Code, it reads `AGENT.md`, sees that the
specification is not written yet, and **interviews you before writing any code** —
identity, users, domain, capabilities, memory, compliance, integrations and scope.
Once you agree, it locks the specification, proposes a development plan for you to sign
off, and then builds one task at a time, each passing the gates before it is committed.

## Quickstart

**You need:**

- `git`, **Node.js 20**, and **Docker** running (the backend tests start a throwaway
  PostgreSQL in Docker; the app's per-user mode needs PostgreSQL).
- [Claude Code](https://claude.com/claude-code) to build your application.
- Python is installed for you: `make install` installs `uv`, which downloads Python 3.12.
- No `make` (plain Windows)? Every command has a direct equivalent — see
  [Without make](#without-make).

**Start a project:**

```bash
# 1. Copy a released Cradle into a new folder, with a fresh git history of its own.
git clone --depth 1 --branch v2.4.0 https://github.com/DarshanaSamanpura/Cradle-2.0.git my-app
cd my-app && rm -rf .git && git init

# 2. Install backend and frontend dependencies.
make install            # Windows cmd: install.bat

# 3. Run the setup wizard: names your product, chooses per-user (accounts and a
#    database, the default) or single (one shared memory, no accounts), and writes
#    backend/.env (with a random JWT secret in per-user mode) and the first parts
#    of AGENT.md.
make init

# 4. Run every check. The first run takes several minutes (around 15 on Windows).
make check              # Windows cmd: check.bat

# 5. Open the folder in Claude Code. It will start the requirements interview.
claude
```

**Before your agents can think and remember**, fill in `backend/.env`:

- `MODEL` and the matching provider key (for example `ANTHROPIC_API_KEY`). Until a key
  is set, chat runs on a built-in echo handler, so the app works without a model.
- `HIPPODB_URL` and `HIPPODB_API_KEY` — the HippoDb memory engine. The hosted engine,
  `https://hypoapi.luthen.ai` (already set in `.env.example`), needs an API key:
  **request one by email at [dev@behaviol.com](mailto:dev@behaviol.com)**. A local engine needs no key.

## Running the app

```bash
make dev                # backend on :8000, frontend on :5173
# or: start.bat / stop.bat (Windows), ./start.sh / ./stop.sh (Linux, macOS)
```

Both servers reload as you edit. For a Linux-identical environment, use
`make docker-dev-up`.

In per-user mode nobody can administer anything until you appoint someone. Register in
the app, then:

```bash
make authz-grant EMAIL=you@example.com                    # make yourself the first administrator
make org-import  EMAIL=you@example.com TEMPLATE=<key>     # import your starting org chart, once
```

Org chart templates live in `backend/agent/org_templates/`.

## Deploying

Cradle deploys with Docker Compose on **one Linux server**. You need Docker, a
PostgreSQL 15+ database with the `pgvector` extension (a managed database is easiest),
and a domain pointing at the server.

```bash
cp backend/.env.example backend/.env
# Set at least: APP_ENV=PROD, FABRIC_STRATEGY=per-user, APP_DB_URL, JWT_SECRET
# (python -c "import secrets; print(secrets.token_hex(32))"), HIPPODB_URL,
# HIPPODB_API_KEY, MODEL and its provider key, and AUDIT_RETENTION_DAYS.
DOMAIN=app.example.com docker compose up -d --build
docker compose ps        # the backend is healthy once the database answers

# Once, after registering in the app:
docker compose exec backend python -m scripts.authz_grant --email you@example.com
docker compose exec backend python -m scripts.org_import  --email you@example.com --template <key>
```

The stack is Caddy (automatic HTTPS; the only service with open ports), the frontend,
the backend and Redis. The backend refuses to start in production with the placeholder
JWT secret. Size the database pool with `APP_DB_POOL_SIZE` (concurrent requests +
`SEAT_WORKERS` + 2). Kubernetes is not supported yet.

## What's in the repository

```
CLAUDE.md          Rules Claude Code follows in every Cradle project
AGENT.md           Your application's specification (filled in by the interview)
STARTER.md         A tour of the repository and where to customise what
Makefile           Every command (make help lists them)
backend/           Python 3.12 + FastAPI
  agent/             the application: services, routes, authorization (authz/),
                     agent runtime, seats, events, org templates, migrations
  scripts/           setup wizard, audits, admin and import tools
  tests/             pytest; fails under 80% coverage of agent/
frontend/          React 19 + Vite + Tailwind 3: login, chat, Screen Assistant,
                   UI building blocks (src/components/ui/)
docs/              guides, reference, Claude Code procedures, decisions, templates
.claude/           Claude Code commands and skills (frontend design and review)
deploy/            Caddy configuration for production
dev_tools/         hippo-ui, a visual browser for HippoDb memory
docker-compose.yml       production stack
docker-compose.dev.yml   Linux-identical development stack
```

## Commands

`make help` lists every command. The ones you will use most:

| Command | What it does |
|---|---|
| `make install` | Create the Python environment and install all dependencies |
| `make init` | Run the setup wizard |
| `make dev` | Run backend and frontend with hot reload |
| `make test` | Run the backend tests (fails under 80% coverage) |
| `make check` | Run every gate: lint, types, security, spec, decisions, frontend, tests, audit |
| `make audit` | Check the 11 platform hardening rules, including dependency CVEs |
| `make register-functions` | Regenerate the capability registry after adding `@requires` |
| `make authz-grant` / `make org-import` | Appoint an administrator / import the org chart |
| `make docker-up` / `make docker-dev-up` | Production stack / Linux-identical dev stack |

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


The `hq-*` and `cr-pull` commands connect to Luthen HQ, an optional service for tracking
projects and client change requests; you do not need them to use Cradle.

## Upgrading a project

A project made from Cradle has its own git history, so it cannot `git pull` new Cradle
releases. Instead, bring the new [`CHANGELOG.md`](CHANGELOG.md) into your project and
follow [`docs/guides/UPGRADING-CRADLE.md`](docs/guides/UPGRADING-CRADLE.md): Claude Code
applies each release's upgrade steps in order.

## Learn more

- **[Documentation site](https://darshanasamanpura.github.io/Cradle-2.0/)** — every guide
  and reference below, searchable.
- **[One-page visual overview](docs/cradle-overview.html)** of the whole platform.
- [HippoDb primer](docs/reference/HIPPODB.md) · [Authorization](docs/reference/AUTHORIZATION.md) ·
  [Virtual employees](docs/reference/VIRTUAL-EMPLOYEES.md) ·
  [Event-driven work](docs/reference/EVENT-DRIVEN-WORK.md) ·
  [Agent runtime](docs/reference/AGENT-RUNTIME.md)
- [Backend recipes](docs/guides/BACKEND-RECIPES.md) ·
  [Prompt cookbook](docs/guides/PROMPT-COOKBOOK.md) ·
  [Model routing](docs/protocols/LLM-ROUTING.md) ·
  [Hardening rules](docs/protocols/HARDENING-TASKS.md)

## The book

*Architecting AI-Native Business Applications with Cradle 2* by Darshana Samanpura
explains the whole architecture, chapter by chapter, using
[Garage Desk](https://github.com/DarshanaSamanpura/garage-desk) as its running example.
[Download the PDF](https://darshanasamanpura.github.io/Cradle-2.0/assets/cradle-2-architecture.pdf)
(free, 329 pages).

## License

Cradle 2.0 is licensed under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE).
