# HARDENING-TASKS.md — Post-implementation hardening for every Cradle agent

At the end of every Phase 1, two hardening steps are mandatory:

1. **Tasks 1–3, 5–11 (automated)** — run `make audit` and fix every reported failure.
   The script `backend/scripts/audit_hardening.py` scans the codebase and exits
   non-zero if any mandate is unsatisfied. A scan that could not run (no
   `node_modules`, npm or pip-audit missing, offline) is listed as **not run — not a
   pass**; under CI (`CI=true`) it fails. `make check` (or `check.bat`) runs this
   audit after every other gate; CI runs the same on every push and pull request.

2. **Task 4 (manual)** — reconcile the Docker dev stack to match what was actually
   built. This cannot be automated; see below.

To add a new automated check: add it to `backend/scripts/audit_hardening.py` and
its test to `backend/tests/test_audit_hardening.py`. To add a new manual task:
append a new numbered section below following the same format.

---

## Task 1 — Chat stream silent or broken at initial `make dev` run

**Applies when:** The agent streams chat over SSE (all Cradle agents).

**Failure mode:** On first `make dev`, the chat stream is silent, or the streamed
response never visually completes — all without any error in the console.

**Fixes:**

1. **Ships in the starter — keep it.** `LITELLM_LOCAL_MODEL_COST_MAP` is set
   **explicitly in `os.environ`** near the top of `backend/agent/server.py`, before
   LiteLLM can be imported. `pydantic-settings` does NOT push `.env` values into
   `os.environ` — LiteLLM never sees them, so a `.env` line alone cannot do this,
   and removing the `os.environ` line silently reintroduces the failure.

2. **Ships in the starter — keep it.** `frontend/src/lib/agui.ts` carries an
   `intentionallyAborted` flag, set by `cancel()` before `abort()`. Every handler
   call is checked against it — text, activity, the run's end and the `catch` — so
   cleanup (unmount, token change, navigating away) cannot surface an `AbortError` as
   a visible error, and a late event cannot land on a newer, live run.

3. ~~Gate the input on connection readiness~~ — **retired under SSE.** The old
   WebSocket version of this task gated the send button on `ws.readyState ===
   WebSocket.OPEN`, because a message sent before the handshake completed was
   silently dropped. A per-request `fetch()` POST has no equivalent pre-send
   connection-handshake state — the request either goes out or it doesn't — so
   this failure mode no longer exists. Keep gating the input on `streaming`
   (don't allow a second send while one is in flight) but nothing more.

4. **Ships in the starter — keep it.** `frontend/src/pages/Chat.tsx` wraps both
   terminal transitions — `onComplete` *and* `onError` — in `flushSync`, so React's
   concurrent scheduler cannot defer the final re-render and leave the composer
   disabled with the last message still looking mid-stream. Both state updates go
   inside one `flushSync` call, making it a single forced commit rather than two:
   ```tsx
   import { flushSync } from 'react-dom';
   onComplete: () => {
     flushSync(() => {
       setStreaming(false);
       setMessages((prev) => prev.map((m) => ({ ...m })));
     });
   }
   ```

5. Make every reverse proxy in front of the SSE endpoint stream instead of
   buffering, and stop it timing the stream out. The sharp edge here is
   `proxy_read_timeout`, which defaults to **60s** in nginx: any generation that
   streams for longer is severed mid-response, and nothing in the application
   can prevent that. Buffering is the lesser risk, because
   `agent/agui/http.py` already sends `X-Accel-Buffering: no` on the
   stream and nginx honours that header — `proxy_buffering off` is kept as
   defence in depth, for the day that header is refactored away or the deployment
   sits behind a proxy that ignores it. The default HTTP/1.0 to the upstream is
   worth fixing for the same reason. None of this shows up under `make dev`,
   where Vite proxies straight through. In `frontend/nginx.conf`, the
   `location /api/` block needs:
   ```nginx
   proxy_http_version 1.1;
   proxy_set_header Connection "";
   proxy_buffering off;
   proxy_cache off;
   proxy_read_timeout 3600s;
   ```
   This is the one Task 1 fix that dev-mode testing cannot catch, which is why
   `make audit` checks the config file directly
   (`check_sse_proxy_buffering`). If the agent is deployed behind an ingress
   Cradle does not own, apply the equivalent there — the check skips when no
   `frontend/nginx.conf` is present.

**Done when:** `make audit` exits clean for Task 1. On first `make dev` the chat
stream responds without a page refresh, the final streamed chunk renders
immediately on receipt, and the same stream still arrives incrementally when
served through the container stack's nginx rather than the Vite dev proxy.

---

## Task 2 — Chat stream busy state blocks all other UI interactions

**Applies when:** The agent streams chat over SSE (all Cradle agents).

**Failure mode:** While the agent is streaming a response, the user cannot switch
chats, navigate to the main menu, or use any other part of the UI — the entire app
feels frozen until the response finishes.

**Fixes:**

1. Scope streaming/loading state (e.g. `isStreaming`, `isLoading`) to the individual
   chat session component only. Navigation, sidebar, and menu components must never
   read or be gated on chat-stream state.

2. Ensure the backend chat stream (`agent/agui/http.py`) is a proper `async` coroutine and
   that `agent.chat()` is awaited without blocking the FastAPI event loop — a
   synchronous handler will freeze all other routes while streaming.

**Done when:** `make audit` exits clean for Task 2. Navigation and sidebar actions
work normally during a streaming response.

---

## Task 3 — Agent response and title lost when user navigates away mid-stream

**Applies when:** The agent streams chat over SSE (all Cradle agents).

**Failure mode:** User navigates away before the response finishes streaming. On
return, the agent's response is gone and the conversation title shows "Untitled" —
even though the LLM completed its work.

**Fixes:**

1. Decouple persistence from client-stream liveness with a `stream_alive` flag,
   checked against `request.is_disconnected()` — collect and persist
   unconditionally; yield an SSE event only while the client is still connected:
   ```python
   stream_alive = True
   async for msg in agent.respond(...):
       collect(msg)
       if stream_alive:
           if await request.is_disconnected():
               stream_alive = False
           else:
               yield _sse(msg)
   persist_response(collected)
   if stream_alive:
       yield _sse({"type": "complete"})
   ```

2. Set the conversation title eagerly — derive it from the user message and persist
   it **before** calling the LLM, then yield the `title` SSE event immediately
   while the client is still guaranteed connected:
   ```python
   if conv_id and title_not_yet_set(conv_id):
       _title = _auto_title(user_message_text)
       persist_conversation_title(conv_id, _title)
       yield _sse({"type": "title", "title": _title})
   # LLM runs after title is already in the DB
   async for chunk in agent.respond(...): ...
   ```

**Done when:** `make audit` exits clean for Task 3. Navigating away mid-stream and
returning shows the full response and correct title.

---

## Task 4 — Windows-to-Linux parity: reconcile and run the Docker dev stack

**Applies when:** The agent is developed on Windows and deployed to a Linux server
(e.g. Google Cloud / Ubuntu).

**Failure mode:** The Cradle scaffold ships default `backend/Dockerfile.dev`,
`frontend/Dockerfile.dev`, and `docker-compose.dev.yml` that assume the default
database and ports. By the end of Phase 1, the implementation may have diverged: the
database may have moved (a managed instance, a different engine), ports may differ,
new services may have been added (Redis, a background worker, a sidecar), or new
system packages may be required. If the Docker dev stack is not reconciled to match
what was actually built, Windows developers will run a stack that doesn't reflect
the real app — and OS-specific failures (path differences, glibc vs Windows
binaries, Linux file-locking behaviour) remain invisible until deployment.

**Fix:** After Phase 1 implementation is complete, audit the Docker dev stack against
the actual codebase and rework it to match. This is a reconciliation pass, not a
greenfield build — the defaults are the starting point, not the end state.

Reconciliation checklist:

1. **Database.** Since v2.0.0 the dev stack already ships its own PostgreSQL
   service, so the common case needs nothing. Reconcile only if the agent uses a
   *different* engine, needs extra system packages for its driver, or expects
   extensions or schemas the stock image does not create. Note that
   `docker-compose.yml` deliberately ships no database service at all: a
   per-user agent deployed from it points `APP_DB_URL` at a database it does
   not manage.

2. **Ports.** If the agent exposes additional ports (e.g. a separate admin UI, a
   gRPC endpoint, a background job dashboard), add them to the relevant service's
   `ports:` block in `docker-compose.dev.yml`.

3. **Extra services.** If the agent depends on services not in the default compose
   (Redis, a message queue, a model inference sidecar, etc.), add them as named
   services with healthchecks and wire their URLs into the backend's `environment:`
   block.

4. **System packages.** Check `backend/pyproject.toml` and any `subprocess` /
   `shutil` calls in the agent code for external binaries. If any are required
   (e.g. `ffmpeg`, `wkhtmltopdf`, `libmagic`), add them to the `apt-get install`
   line in `backend/Dockerfile.dev`.

5. **Environment variables.** Compare `backend/.env.example` against the
   `environment:` block in `docker-compose.dev.yml`. Every variable the agent needs
   must either be present in `backend/.env` (picked up via `env_file`) or have a
   container-appropriate default set explicitly in `docker-compose.dev.yml`.

6. **Rebuild and smoke-test:**
   ```
   docker compose -f docker-compose.dev.yml up --build
   # or: make docker-dev-up
   ```
   Then confirm:
   - `http://localhost:5173` loads without errors.
   - Chat stream responds on the first message with no page refresh.
   - Navigate away mid-stream and return — response and title are intact.
   - Edit a backend Python file on the host — uvicorn reloads inside the container.
   - Edit a frontend file on the host — browser updates via HMR.

   Edit **on the host**, not inside the container: an edit made inside raises an
   inotify event and reloads even when the host path is broken. On a Windows or
   macOS host, bind-mounted edits raise no such event, which is why
   `docker-compose.dev.yml` sets `WATCHFILES_FORCE_POLLING` and
   `CHOKIDAR_USEPOLLING` — keep them if you rework the stack.

**Done when:** The smoke-test in step 6 passes and all rework changes to
`Dockerfile.dev` / `docker-compose.dev.yml` are committed in the same hardening
commit as the `make audit` fixes.

---

## Task 5 — Unprotected API routes in per-user mode

**Applies when:** The agent uses per-user fabric (`FABRIC_STRATEGY=per-user`).

**Failure mode:** A developer adds a new `/api/` route during feature work and
forgets to call `_require_user`. The route compiles and tests pass (if tests mock
auth), but in production any unauthenticated caller can reach it. Static analysis
does not catch this — it is a semantic omission, not a type or lint error.

**Fix:**

For every flagged route, do one of the following:

1. **Add auth** — call `_require_user(settings, authorization)` inside the handler.
   Follow the pattern in `agent/routes/auth_routes.py → me_authed`. Route handlers are
   top-level functions reading `Settings` via `Depends(get_settings)` (from
   `agent/routes/dependencies.py`) — never a closure nested inside an app factory; see
   `docs/guides/BACKEND-RECIPES.md` → "Handlers are top-level functions, not closures":
   ```python
   # agent/routes/<domain>_routes.py
   from agent.routes.auth_routes import _require_user
   from agent.routes.dependencies import get_settings

   router = APIRouter()

   @router.get("/api/my-new-route")
   def my_route(
       authorization: str | None = Header(default=None),
       settings: Settings = Depends(get_settings),  # noqa: B008 — FastAPI DI, not a real call
   ) -> dict:
       claims = _require_user(settings, authorization)
       # ... use claims.user_id

   # Nothing to add to agent/server.py: every module-level `router` in
   # agent/routes/ is included at startup (CRADLE-DECISIONS.md #67)
   ```

2. **Declare it public** — if the route genuinely has no user-specific data and
   cannot be abused by an unauthenticated caller, add it to the exemption list
   in `backend/pyproject.toml`:
   ```toml
   [tool.cradle.auth]
   public_routes = [
       "GET /api/health",
       "POST /api/register",
       "POST /api/login",
       "GET /api/my-new-public-route",   # ← add here with a comment explaining why
   ]
   ```
   Default public routes (`/api/health`, `/api/register`, `/api/login`) are
   already in the list — do not remove them.

3. **It is on a single-fabric-only router** — routes on a router that is only
   mounted when `FABRIC_STRATEGY=single` do not exist in per-user mode. Name the
   router in `single_fabric_routers` and the check skips its routes:
   ```toml
   [tool.cradle.auth]
   single_fabric_routers = ["single_router"]   # auth_routes' anonymous /api/me
   ```

A route that needs the caller's identity and permissions should take
`principal: Principal = Depends(get_principal)` (`agent/routes/identity.py`) —
it authenticates through `_require_user`, and the check recognises it.

**Done when:** `make audit` exits clean for Task 5. Every `/api/` route either
calls `_require_user` or `get_principal`, appears in the `public_routes` list, or
sits on a declared single-fabric router.

---

## Task 7 — Python dependency CVE vulnerabilities (pip-audit)

**Applies when:** The backend venv exists and pip-audit is installed (it is a dev dependency — run `make install`).

**Failure mode:** A Python package in the venv has a published CVE that was patched in a later version. The code compiles and all tests pass — the vulnerability is only in a dependency's code, not the agent's own logic. Without scanning, it goes undetected until an external audit or a security incident.

**Fix:**

For each flagged package, upgrade it to the fix version reported in the failure message:

```bash
cd backend
uv pip install "<package>>=<fix_version>"
```

If no fix version is available, check the advisory for a workaround or alternative package, and document the decision in a comment in `pyproject.toml`.

After patching, re-run `make audit` to confirm the finding is resolved.

**Done when:** `make audit` exits clean for Task 7. No packages in the venv have known CVEs.

---

## Task 8 — npm dependency CVE vulnerabilities (npm audit)

**Applies when:** `frontend/package.json` and `frontend/node_modules/` exist (i.e. `npm install` has been run).

**Failure mode:** An npm package in `node_modules` has a published CVE. The app builds and runs correctly — the vulnerability is in a transitive dependency. Without scanning, it is invisible until an external audit or a supply chain incident.

**Fix:**

Run npm's automatic patcher first:

```bash
cd frontend
npm audit fix
```

For findings that `npm audit fix` cannot resolve automatically (breaking changes, no available fix), inspect the advisory:

```bash
npm audit
```

If a breaking upgrade is required, test the change manually before committing. If the risk is accepted instead — no fix yet, or a major upgrade taken as its own work — record it in `backend/pyproject.toml`:

```toml
[tool.cradle.audit]
accepted_npm = [
    { package = "braces", review_by = "2026-12-31", reason = "build tooling only; fixed by Tailwind 4, its own work" },
]
```

Each entry needs the package, an honest reason and a review date. Until that date the finding is skipped; after it, the audit fails again. Accepting a risk is a decision: add a `docs/decisions/DECISIONS.md` entry.

After patching, re-run `make audit` to confirm findings are resolved.

**Done when:** `make audit` exits clean for Task 8. No npm packages have known CVEs at moderate severity or above.

---

## Task 6 — LLM routing configured but ModelRouter not wired into BaseAgent

**Applies when:** `LLM_ROUTING_MODELS` and `LLM_ROUTER_MODEL` are both set in `.env` and the
SDK is wired — always, since the reference runtime (`backend/agent/runtime/`) is; this
task matters when a project replaces it with its own handler.

**Failure mode:** A developer sets up multi-model routing in `.env` but instantiates `BaseAgent`
with `model=settings.model` instead of `llm=ModelRouter(...)`. `BaseAgent` has no way to infer
routing intent from environment variables — it only routes when handed a `ModelRouter` object via
the `llm=` parameter. The result: no error, no warning, and routing is silently ignored; every
turn uses the default `MODEL` regardless of what `LLM_ROUTING_MODELS` says.

**Fix:**

Replace the `model=` pattern in the handler with a `ModelRouter` when routing is configured,
as `backend/agent/runtime/llm.py:build_llm` does:

```python
import json
from hippodb_agent.core.llm import ModelRouter

if settings.llm_routing_models and settings.llm_router_model:
    routing_map = json.loads(settings.llm_routing_models)
    llm = ModelRouter(routing_models=routing_map, router_model=settings.llm_router_model)
    agent = BaseAgent(role=role, registry=registry, llm=llm)
else:
    agent = BaseAgent(role=role, registry=registry, model=settings.model)
```

Both branches must be present so the agent works in single-model mode (default) and routing mode
(opt-in via `.env`). See `docs/llm-routing.md` for the full integration guide.

**Done when:** `make audit` exits clean for Task 6. The agent uses `ModelRouter` when routing
vars are set and falls back to single-model when they are not.

---

## Task 9 — Authorization invariants the type checker cannot see

**Applies when:** the project has `backend/agent/services/` — which every Cradle
project does once it includes the authorization framework, which ships `services/authz_admin/`. Each
check is a no-op without it.

**Failure mode:** the authorization framework (`docs/reference/AUTHORIZATION.md`)
enforces access in the service layer. That holds only while a handful of
conventions hold, and breaking any of them compiles, passes tests that do not
look for it, and ships a hole: a route that queries the database itself, a
public service function nobody decorated, a registry that no longer matches the
code, a capability labelled `read` that writes, a service raising
`HTTPException`. Each is checked by reading the source, never importing it —
`backend/scripts/audit_authz.py`, tested in `backend/tests/test_audit_authz.py`.

**9a — Adapters reach data only through services.** Modules in `agent/routes/`,
`agent/toolkits/` and `agent/tools.py` must not import `psycopg`, `agent.db` or
`agent.transactions`, nor take `get_db_conn`/`get_db_pool`. Fix: move the query
into a service and call it. The framework's own machinery — `authz/`, `events/`,
`db.py`, `transactions.py`, `server.py` — does the guarding and is not an
adapter. A file that genuinely runs before any principal exists is declared:
```toml
[tool.cradle.authz]
adapter_db_access = [
    "agent/routes/auth_routes.py",   # register/login: no principal exists yet
    "agent/routes/dependencies.py",  # provides the connection
]
```
Declaring the list replaces the default, so keep both entries.

**9b — Every public service function is a capability.** In a public module under
`services/`, every public module-level function carries `@requires` and takes
`principal` first. Fix: declare the capability, or make the function private —
`_name`, or move it to a `_module.py` (as `authz_admin/_reach.py` is).

**9c — The registry matches the code.** `agent/authz/registry.json` is exactly
what `make register-functions` produces, in both directions. Fix: run it and
commit the result with the code — never hand-edit the file.

**9d — A risk class is never lower than the code evidences.** A capability's
declared `risk` is compared with its body and every module-local helper it
calls: `INSERT`/`UPDATE`/`DELETE`/`MERGE` evidence `write`, `DROP`/`TRUNCATE`
`irreversible`, and `httpx`/`requests`/`urllib`/`aiohttp`/`smtplib`/`boto3`/
`socket` `external`. Fix: raise the risk class. Raising is always allowed, and an
unclassified capability is already treated as most restrictive. Not seen: work
done in another module — keep writes in the service module that declares them,
or classify conservatively.

**9e — Services never speak HTTP.** No `fastapi`/`starlette` import and no
`HTTPException` under `services/`. Fix: raise a domain exception from
`agent/services/errors.py` (`NotFound`, `Refused`, `Conflict`, `Invalid`) — the
route layer maps it to a status in `agent/routes/errors.py`.

**9f — Every tool except the memory tools is a capability.** A `CustomTool(...)`
in `agent/tools.py` or `agent/toolkits/` must have a `handler` that resolves to a
function carrying `@requires` (followed through imports and package
re-exports); an SDK `BaseTool` subclass in `agent/toolkits/` must call one from
`execute`. A lambda or a handler the check cannot trace fails. Fix: point the
tool at the service function, or declare the tool's own function in `toolkits/`
with `@requires`. A memory tool you write yourself is exempted by name in
`[tool.cradle.authz] memory_tools` — not by a `memory_` prefix, which anyone could
use. Lives in `backend/scripts/audit_authz_tools.py`.

**9g — Work outside the system holds no transaction.** A capability declared
`risk="external"` or `outside=True` — it calls a model or an outside service —
must not be `@transactional`: the unit would hold its connection, and whatever it
locked, for the whole outside call. Fix: drop `@transactional` and move the reads
and writes into short `@transactional` helpers called before and after the outside
call (`CRADLE-DECISIONS.md` #47, #63).

**Done when:** `make audit` reports no Task 9 failures.

---

## Task 10 — Screens that go around the shared frontend building blocks

**Symptom:** an admin page shows a refusal in its own words, or "Error" for a
reason the server spelled out; a person holding two seats meets a raw 409; an
approval keeps failing because the screen sent no version; a "(not visible to
you)" record becomes a dead link. None of these is a security hole — the server
refuses anything unauthorised whatever the UI does — but each makes the product
confusing, and each was a rule in a guide that nothing checked.

**Mandate:** a project's own screens (`frontend/src` minus `lib/`, `types/`, the
shared components and tests) use the building blocks. Every rule has an ID, the
same in the audit message, `docs/guides/FRONTEND-CONFORMANCE.md` and the PR
checklist.

| Rule | Runs when | A screen must |
|---|---|---|
| F1 | always | call the backend through `apiRequest`, never `fetch('/api…')` |
| F2 | always | branch on `err.status` / `err.code`, never on the wording of `detail` or `message` |
| F3 | always | render an error only with `<Refusal>` |
| F4 | always | read the caller's capabilities only through `useCan` / `RequireCapability` |
| F5 | either UI | wrap routes under the guarded prefixes in `RequireCapability` |
| F6 | either UI | write grants, members, restrictions, holders and delegations with `useAccessMutation` |
| F7 | either UI | put each guarded route inside `<SeatGate>` (on it, a parent layout route, or around the routes) |
| F8 | virtual employee screens | send inbox decisions and messages only through `lib/inbox.ts` |
| F9 | virtual employee screens | apply setup proposals only through `applyProposals`, talk through `useConverse` |
| F10 | virtual employee screens | show a limit or filter only through `<RuleText>` |
| F11 | virtual employee screens | link a case only through `<CaseRef>` |

"Authorization screens" means a screen uses `/api/admin` or `types/authz`;
"virtual employee screens", `/api/org`, `/api/inbox`, `/api/process` or their
types. A project with neither runs F1–F4 only. F5 and F7 check each guarded route,
counting a guard on the route, on a parent `<Route>` or on an element around it. Guarded route prefixes default to
`/admin`, `/org`, `/agents`, `/inbox`, `/process`; change them in
`frontend/conformance.json` (`{"guardedPrefixes": [...]}`).

**Opting out:** `// conformance-ignore F<n>: <reason>` on the line or the line
above. The reason is required; every opt-out is printed on each `make audit` run,
pass or fail, so it is reviewed rather than silent.

These checks read the code: they catch mistakes, not a determined bypass. Lives in
`backend/scripts/audit_frontend.py`.

**Done when:** `make audit` reports no Task 10 failures.

---

## Task 11 — A multi-tenant product that never verifies invited emails

**Symptom:** in a product serving several organisations, invited people never
join their organisation — or, if a project wired joining itself, whoever
registered an invited address first joined someone else's organisation.

**Mandate:** a project whose AGENT.md §10 says `**Tenancy:** multi` installs an
email verifier: `agent.authz.tenancy.install_email_verifier(verifier)` at import,
where `verifier(user_id, email)` returns `True` only once the application has
verified that the signed-in person controls the address — an emailed link, a
code, single sign-on. How is the project's choice; Cradle sends no mail. Without
a verifier nobody joins by invitation (`AUTHORIZATION.md` §3, `CRADLE-DECISIONS.md` #53).
A single-tenant project (`**Tenancy:** single`) needs none; `make audit-agent-md`
asks a filled-in §10 to say which.

The check reads the code for the install call outside the seam: it catches a
missing verifier, not a verifier that says yes to everyone. Test the project's
own verifier like any capability. Lives in `backend/scripts/audit_tenancy.py`.

**Done when:** `make audit` reports no Task 11 failure.

---
