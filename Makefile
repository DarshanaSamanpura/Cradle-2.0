# Cradle — agent scaffold
# Use `make help` to list targets.
#
# Layout:
#   backend/   — Python agent + FastAPI server (.venv lives here)
#   frontend/  — Vite/React/Tailwind chat UI
#   k8s/       — Kubernetes manifests
#   docs/      — extra documentation
#   AGENT.md   — the BRD; source of truth for what this agent IS
#
# Cross-platform: Linux / macOS and Windows.
#   Git Bash / make:  use the targets below as normal.
#   Windows cmd only: run install.bat (setup), start.bat / stop.bat (dev servers).
# Package manager: uv  https://docs.astral.sh/uv/
#   Production deps — use `cd backend && uv add <pkg>`                 (tracked in pyproject.toml + uv.lock)
#   Dev / test deps — use `cd backend && uv add --optional dev <pkg>`  (tracked in pyproject.toml + uv.lock)

.PHONY: help ensure-uv install init dev backend-dev frontend-dev register-functions authz-grant org-import \
        check test test-cov lint typecheck seed clean docker-up docker-down \
        docker-dev-up docker-dev-down audit audit-agent-md audit-decisions \
        fix-decisions cut-patch cr-pull hq-sync hq-update

# ── OS detection ──────────────────────────────────────────────────────────────
# $(OS) = 'Windows_NT' on Windows; absent on Linux / macOS.
ifeq ($(OS),Windows_NT)
  PY := backend/.venv/Scripts/python.exe
else
  PY := backend/.venv/bin/python
endif

# ── Help ──────────────────────────────────────────────────────────────────────
help:  ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

# ── uv bootstrap ─────────────────────────────────────────────────────────────
# Windows: auto-installs via PowerShell (requires Git Bash for make).
# Linux/macOS: auto-installs via the official curl installer.
# '## ...' on else branch only — avoids duplicate entries in `make help`.
ifeq ($(OS),Windows_NT)
ensure-uv:
	@command -v uv >/dev/null 2>&1 || \
		(echo "uv not found — installing via PowerShell ..." && \
		powershell.exe -NoProfile -ExecutionPolicy Bypass \
		  -Command "irm https://astral.sh/uv/install.ps1 | iex" && \
		echo "Installed. If uv is still not found, open a new terminal and re-run.")
else
ensure-uv:  ## Check for uv; auto-installs if missing
	@command -v uv >/dev/null 2>&1 || \
		(echo "uv not found — installing ..." && \
		curl -LsSf https://astral.sh/uv/install.sh | sh && \
		echo "Installed. If uv is not in PATH yet, open a new terminal and re-run 'make install'.")
endif

# ── Setup ─────────────────────────────────────────────────────────────────────
ifeq ($(OS),Windows_NT)
install:  ## Create venv and install all deps (hippodb-agent-sdk included, from PyPI)
	cmd /c install.bat
else
install: ensure-uv  ## Create venv and install all deps (hippodb-agent-sdk included, from PyPI)
	uv sync --directory backend --python 3.12 --extra dev
	cd frontend && npm install
endif

init:  ## Run the init wizard — fills backend/.env and AGENT.md from your answers
	$(PY) backend/scripts/init.py

# ── Dev servers ───────────────────────────────────────────────────────────────
# Windows: delegates to start.bat which spawns two cmd windows.
# Linux/macOS: backgrounds backend, foregrounds Vite (Ctrl-C stops both).
ifeq ($(OS),Windows_NT)
dev:
	cmd /c start.bat
else
dev:  ## Run backend (:8000) + frontend (:5173) concurrently (Windows: use start.bat)
	@echo "Starting Hipo Agent backend on :8000 and frontend on :5173 ..."
	cd backend && ../$(PY) -m uvicorn agent.server:app --reload --port 8000 &
	cd frontend && npm run dev
endif

backend-dev:  ## Backend dev server only (uvicorn :8000 with --reload)
	cd backend && ../$(PY) -m uvicorn agent.server:app --reload --port 8000

frontend-dev:  ## Frontend dev server only (Vite :5173)
	cd frontend && npm run dev

# ── Testing / quality ─────────────────────────────────────────────────────────
test:  ## Run backend test suite — fails under 80% coverage on agent/
	cd backend && ../$(PY) -m pytest

test-cov:  ## Run tests + open HTML coverage report
	cd backend && ../$(PY) -m pytest
	@echo "Open backend/htmlcov/index.html in your browser."

check:  ## Every gate, fast to slow — lint, types, security, AGENT.md, decisions, frontend, tests, audit (Windows cmd: check.bat)
	cd backend && ../$(PY) -m ruff check agent tests scripts
	cd backend && ../$(PY) -m mypy agent scripts
	cd backend && ../$(PY) -m bandit -q -c pyproject.toml -r agent
	$(PY) backend/scripts/audit_agent_md.py
	$(PY) backend/scripts/audit_decisions.py
	cd frontend && npx tsc -b && npx eslint . && npx vitest run
	cd backend && ../$(PY) -m pytest
	$(PY) backend/scripts/audit_hardening.py

lint:  ## Run ruff over backend
	cd backend && ../$(PY) -m ruff check agent tests scripts

typecheck:  ## Run mypy on backend/agent/
	cd backend && ../$(PY) -m mypy agent

# ── Seeds / data ──────────────────────────────────────────────────────────────
register-functions:  ## Regenerate agent/authz/registry.json from @requires declarations
	cd backend && ../$(PY) -m scripts.register_functions

authz-grant:  ## Make a registered user an administrator: make authz-grant EMAIL=you@x.com [TENANT="Garage A"] [GROUP=authz-admins] [CAPABILITIES="employee:*,payroll:read"]
	@test -n "$(EMAIL)" || (echo "usage: make authz-grant EMAIL=you@example.com [GROUP=authz-admins] [CAPABILITIES=\"res:*,res:act\"]" && exit 2)
	cd backend && ../$(PY) -m scripts.authz_grant --email "$(EMAIL)" --group "$(or $(GROUP),authz-admins)" $(if $(CAPABILITIES),--capabilities "$(CAPABILITIES)") $(if $(TENANT),--tenant "$(TENANT)")

org-import:  ## Import the project's starting org chart once and bind its groups: make org-import EMAIL=admin@x.com TEMPLATE=<key>
	@test -n "$(EMAIL)" -a -n "$(TEMPLATE)" || (echo "usage: make org-import EMAIL=admin@example.com TEMPLATE=<org template key>" && exit 2)
	cd backend && ../$(PY) -m scripts.org_import --email "$(EMAIL)" --template "$(TEMPLATE)"

seed:  ## Load seed concepts into the configured HippoDb fabric (idempotent)
	$(PY) backend/scripts/seed_load.py

# ── Cleanup ───────────────────────────────────────────────────────────────────
clean:  ## Remove caches and coverage artifacts
	rm -rf backend/.pytest_cache backend/htmlcov backend/.coverage backend/coverage.xml backend/.ruff_cache backend/.mypy_cache
	find . -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true

# ── Docker ────────────────────────────────────────────────────────────────────
docker-up:  ## Production stack: docker compose up -d --build (Caddy TLS, frontend, backend, Redis) — README → Deploying
	docker compose up -d --build

docker-down:  ## docker compose down
	docker compose down

docker-dev-up:  ## Start Linux-parity dev stack with bind mounts + hot reload (:5173)
	docker compose -f docker-compose.dev.yml up -d

docker-dev-down:  ## Stop the dev stack
	docker compose -f docker-compose.dev.yml down

audit:  ## Run platform hardening mandate checker (all tasks incl. dep CVE scan)
	$(PY) backend/scripts/audit_hardening.py

audit-agent-md:  ## Check AGENT.md has every front-matter key/section docs/templates/agent-md-template.md defines
	$(PY) backend/scripts/audit_agent_md.py

# ── Decisions log merge collisions ───────────────────────────────────────────────
audit-decisions:  ## Check docs/decisions/DECISIONS.md for duplicate "#" (run after merging)
	$(PY) backend/scripts/audit_decisions.py

fix-decisions:  ## Renumber duplicate decisions via git-blame commit date; cascades cross-refs
	$(PY) backend/scripts/fix_decisions.py

# >>> cradle-core-only
# ── Patch releases (maintainers only) ────────────────────────────────────────────
# Template-only: Luthen HQ's provisioning strips everything between these marker
# lines from a new project's Makefile (agent/provisioning/seed_repo.py in the
# Luthen HQ repo). Do not rename the marker lines.
# Usage: make cut-patch FROM=v1.1.1 TO=v1.1.2
cut-patch:  ## Generate a self-contained cradle-patch-<from>-to-<to>.py for a patch release
	$(PY) backend/scripts/cut_patch_release.py $(FROM) $(TO)
# <<< cradle-core-only

# ── Luthen HQ delivery reporting ────────────────────────────────────────────────
hq-sync:  ## Report DEVELOPMENT_PLAN.md status to Luthen HQ
	$(PY) backend/scripts/hq_report.py

hq-update:  ## Self-update backend/scripts/hq_report.py from Luthen HQ
	$(PY) backend/scripts/hq_report.py --update

cr-pull:  ## Pull pending Client Request files from Luthen HQ into docs/client-requests/
	$(PY) backend/scripts/hq_report.py --pull-crs
