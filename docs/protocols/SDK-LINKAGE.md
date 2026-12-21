# Linking the SDK — reference

Read this when wiring the real model (root `CLAUDE.md` → "Procedures"). It has
*when* to trigger the wiring and the two-step protocol (below), then three things the
reference runtime applies: the **timeout-wrapping pattern** every wiring should include, a
list of **known `hippodb-agent-sdk` issues** to check against before assuming a strange
symptom is your own code's bug, and how to enable real **token-by-token streaming**.

---

## Wiring the SDK (when wiring the real LLM)

The default Hipo Agent runs on `EchoHandler` — no LLM needed, the chat
round-trip works on day zero. `hippodb-agent-sdk` is a public PyPI
package, pinned exactly (`==`) in `backend/pyproject.toml`'s
`[project.dependencies]`, so `make install` (or `install.bat`) already
pulls it into `backend/.venv` on every fresh clone — there is no
separate install step, no registry auth, nothing for the dev to
remember. When the dev is ready to plug in the real SDK, **you drive
the wiring**, not the install.

### When to trigger this protocol

Initiate it the moment any of the following happens:

- Dev says: *"wire the LLM"*, *"replace EchoHandler"*, *"connect the SDK"*, *"start using the real model"*, or similar.
- You're about to write code that imports from `hippodb_agent` and it would currently fail.
- Dev asks to implement a feature that requires SDK primitives (e.g., MemoryRemember, MemoryThink, BaseAgent).

Don't initiate it during the BRD interview, during seed authoring, or
when the dev is still working with EchoHandler. The whole point of
EchoHandler is to defer wiring the real model until it's actually
needed — the SDK already sitting in the venv doesn't change that.

### The protocol — two steps

**Step 1. Confirm the SDK is importable.** It should already be, since
`make install` treats it like any other dependency:

```bash
# Linux / macOS:
backend/.venv/bin/python -c "import hippodb_agent; print(hippodb_agent.__version__)"
# Windows (Git Bash):
backend/.venv/Scripts/python.exe -c "import hippodb_agent; print(hippodb_agent.__version__)"
```

If it fails, re-run `make install` (or `install.bat`) first — don't
hand-install the package one-off; the version pin lives in
`backend/pyproject.toml` and should stay the single source of truth.

**Step 2. Configure the model — the wiring already exists.** Cradle ships a
reference agent runtime (`backend/agent/runtime/`, `docs/reference/AGENT-RUNTIME.md`,
`CRADLE-DECISIONS.md` #45): set a provider key and the models in `AGENT.md` §7 → Models
in `backend/.env`, and `make_handler` returns the reference chat handler while
startup installs the reference seat handler, setup assistant and approval
classifier. Do not rewrite them by default — replace one only for a reason
recorded in §7 → Models, by returning your own handler from `make_handler` or
installing your own at import (`install_handler`, `setup_assistant.install`,
`approval_classifier.install`); startup never replaces one already installed. Before changing anything under
`agent/runtime/`, read the **installed** SDK source under
`backend/.venv/Lib/site-packages/hippodb_agent/` (Windows) or
`backend/.venv/lib/python*/site-packages/hippodb_agent/` (Unix) — don't guess
from memory; the SDK API evolves — and test with a fake LLM client
(`backend/tests/runtime/fakes.py`), never real API calls in CI.

**Read `docs/protocols/SDK-LINKAGE.md` before touching the runtime.** It lists
the known `hippodb-agent-sdk` bugs (hangs with no timeout, a broken
tool-re-indexing skip-check, silent fabric-deletion failures, an unbounded
un-scoped `history` list, and a discovery two-phase search whose typed pass
could stop running), what Cradle mitigates and what only the SDK maintainers
can fix. The reference runtime applies the mitigations: `asyncio.wait_for`
around building a session and around every turn, `litellm.request_timeout`
for one LLM round, `FabricNotFoundError` caught and the fabric recreated
(`agent/runtime/session.py`). Keep them in any replacement — a downstream team
hit the un-mitigated version in production.

**A runtime that skips `AgentRunner`** — as Cradle's does, building
`BaseAgent` directly — **must call `discovery.index_tools()` itself, once per
turn**, before dispatching to the agent. `index_tools()` is only ever invoked
from `AgentRunner._initialize()`, so without it a discovery-gated business tool
stays permanently invisible with no error. `run_turn` does this; it is safe to
call unconditionally (see `docs/protocols/SDK-LINKAGE.md`).

**Mandatory: always wire the routing if/else, even when the dev only
mentions single-model today.** Never write `BaseAgent(..., model=settings.model)`
alone — it silently ignores routing vars if the dev ever enables them.
`agent/runtime/llm.py:build_llm` is the reference; the pattern is:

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

This makes switching from single-model to routing a `.env`-only change
with no code edits. See `docs/protocols/LLM-ROUTING.md`. `make audit` Task 6
catches violations.

The Java HippoDb engine itself — the process listening on port 7700 —
is **not** something you set up. The dev runs that themselves. Your
job ends at "the SDK imports cleanly and the handler is wired."

### Bumping the SDK version

`hippodb-agent-sdk` is pinned exactly (`==`) in `backend/pyproject.toml`'s
`[project.dependencies]` — that pin is the single source of truth for
which version is installed, no separate note to keep in sync. Bump it
deliberately when adopting new SDK behavior, never via an open range:

```bash
cd backend && uv add hippodb-agent-sdk==<new-version>
```

Then re-run `make install` (or `install.bat`) so `backend/.venv` picks
up the new pin, and re-read the installed source under
`backend/.venv/lib/python*/site-packages/hippodb_agent/` before relying
on any new API surface — don't assume it matches what you last read.

---

## Known `hippodb-agent-sdk` issues (pin history: `1.2.2` → `1.2.3` → `1.3.0`)

Issues #1–#3 came from real production incident reports filed by downstream
teams building Cradle-based agents, against `hippodb-agent-sdk==1.2.2`.
Issues #4 and #5 were added from a separate code-review pass over the
installed `1.2.3` source, not from an incident report — they're no less
real for that; they just haven't (yet) caused a reported production
incident. All five are bugs **inside the SDK package itself** — nothing
here is fixable by editing this repo's code, because this repo doesn't (and
can't) vendor or patch a pinned PyPI dependency; each can only be closed by
an upstream fix we then pick up via a version bump. **#6** came later (2026-10-22, from Garage Desk) and is the
exception: Cradle works around it in its own code until the pin reaches `2.0.0`.

**Current pin: `1.3.0`.** Confirmed by reading the installed source directly
(`backend/.venv/lib/python3.12/site-packages/hippodb_agent/`) — not assumed
from a changelog or release announcement:

- **#1** — still fixed (unchanged since `1.2.3`).
- **#4 and #5 — now fixed.** Both confirmed by reading the relevant modules
  in full, not just checking for a mentioned keyword; see their sections
  below for exactly what changed.
- **#3 — its highest-priority SDK-side ask delivered.** A typed
  `FabricNotFoundError` now exists and genuinely propagates out of
  `ToolRegistry.execute()`/`ToolDiscovery._find_tools()` and, from there,
  out of `BaseAgent.chat()` itself — confirmed by tracing every call site,
  not just finding the class defined. The remaining, lower-priority asks
  (a distinguishable "recreated vs. first-created" signal from
  `create_fabric()`, a lifecycle hook, backup/restore automation/guidance)
  are still open.
- **#2 — the reported symptom's specific mechanism is now bounded**, though
  the deeper root cause is still unconfirmed either way. See its section
  below — still worth keeping the Cradle-side timeout wrap as defense in
  depth.

Re-check this list the same way (read the installed source, don't assume)
on every future bump — this pass is exactly why #3 and #2 above turned out
to be more nuanced than a flat "fixed"/"still open," and a keyword search
alone would have missed both nuances.

### 1. `ToolDiscovery.index_tools()`'s "already indexed" skip-check was broken

**✅ Fixed in `1.2.3`.** Confirmed by reading
`hippodb_agent/tools/discovery.py` in the installed `1.2.3` package:

- The skip-check now calls `self.hippo.list_concepts(types=["TOOL"],
  label_like=indexable[0])` — an exact-label lookup — instead of the old
  `self.hippo.query(indexable[0])` semantic-router call that unreliably
  misfired on a bare tool identifier and triggered a full re-index almost
  every time.
- The skip-check's `except Exception as e` now logs at `debug`
  (`"Tool-index skip-check failed (%s) — proceeding to (re)index"`) instead
  of silently swallowing the failure.
- A new process-lifetime cache (`_indexed_fabrics`, a module-level
  `set[tuple[base_url, fabric]]`) makes `index_tools()` a zero-round-trip
  no-op for every call after the first, for the same fabric, in the same
  process — stronger than what was originally asked (a defensive/idempotent
  fallback pass); this instead skips the fallback pass entirely on repeat
  calls, which is exactly the shape of the original symptom (a host app
  that builds a fresh `AgentRunner` per chat session).

Original symptom (100+ redundant HTTP round-trips, 50–115s durations, on a
fabric indexed moments earlier) should no longer reproduce. No Cradle-side
code change was ever needed for this one — it required only the version
bump.

### 2. First-time fabric seeding can hang indefinitely, no error, no timeout

**🟡 Reported symptom's specific mechanism now bounded in `1.3.0`** —
confirmed by reading `tools/discovery.py`: every `link()` call in the
same-domain linking loop is now wrapped in `asyncio.wait_for(...,
timeout=_LINK_TIMEOUT)` (`_LINK_TIMEOUT = 5.0`), and a timeout there raises
a typed `HippoTimeoutError` (logged via `log.warning`) instead of the old
bare `except Exception: pass`. This is exactly SDK-side asks #2 and #3
below, delivered. The specific reported symptom — a `link()` call during
first-time fabric seeding that hung forever with zero logging — should no
longer reproduce: it now fails loudly within 5 seconds at the worst.

**Still unconfirmed either way: SDK-side ask #1** — whether `HippoClient`'s
own `httpx.Timeout(60.0, connect=10.0)` (`memory/client.py`, byte-for-byte
unchanged from `1.2.3`) can itself fail to fire (the original "dead
keep-alive connection reuse" hypothesis). `1.3.0`'s fix works regardless
of whether that question is ever answered, since it wraps the call in its
*own*, separate, shorter timeout rather than depending on the shared
client's — but if that underlying `httpx` question is real, some other
call path not covered by this specific wrap could still be exposed to it.

**The Cradle-side timeout wrap below is still worth keeping as defense in
depth** — it costs nothing, and it covers the whole session-build/chat
call regardless of which internal SDK call path (if any still exists)
might hang.

**Original symptom (pre-`1.3.0`):** a brand-new fabric's first
`AgentRunner._initialize()` → `index_tools()` same-domain linking loop made
one `HippoClient.link()` HTTP call that never returned — no exception, no
timeout firing (well past the client's own configured
`httpx.Timeout(60.0, connect=10.0)`), the awaiting coroutine never
resumed. Because this seeding call sits on the critical path of a new
user's *first* chat turn, the whole turn (and the SSE/WS stream the
frontend was waiting on) hung forever.

- **SDK-side (file upstream, not fixable here):**
  1. ⚠️ Still open — reproduce/confirm whether `HippoClient`'s configured
     `httpx.Timeout` can fail to fire (dead keep-alive connection reuse is
     the leading guess). Moot for this specific symptom now that #2/#3
     below are fixed, but a real question for any other call path that
     depends on the shared client's own timeout alone.
  2. ✅ Fixed in `1.3.0` — the same-domain linking loop's `except Exception:
     pass` is gone; a timeout now raises a logged, typed
     `HippoTimeoutError`.
  3. ✅ Fixed in `1.3.0` — `_LINK_TIMEOUT = 5.0`, a bounded per-call
     override distinct from the shared client's own timeout, applied via
     `asyncio.wait_for` around each `link()` call.
  4. Not separately verified — `_link_one` calls are gathered concurrently
     (`asyncio.gather`, bounded by a semaphore) in `1.3.0`; whether that's
     new or unchanged from `1.2.3` wasn't checked, since the per-call
     timeout above already closes the reported symptom either way.
- **Cradle-side — still worth applying as defense in depth:**
  wrap both the session-build call (`AgentRunner._initialize()`, wherever
  your `_build_session`-equivalent calls it) and `BaseAgent.chat()`/
  `chat_with_image()` in `asyncio.wait_for(..., timeout=...)`. A hung SDK
  dependency then fails *that one request* with a friendly message instead
  of hanging the connection forever. See the pattern below — this is a
  proven mitigation, not a guess (a downstream team hit exactly this in
  production and shipped this wrapper as the fix on their side).

### 3. A deleted/recreated HippoDb fabric fails completely silently

**🟢 Highest-priority SDK-side ask fixed in `1.3.0`** — confirmed by
reading the installed source in full, not just checking a class exists:
`hippodb_agent/exceptions.py` now defines `FabricNotFoundError`, raised by
`memory/client.py` when a fabric-scoped call 404s and a follow-up check
confirms the fabric is genuinely gone. Traced every call site that used to
swallow it generically: `tools/registry.py` (4 sites) and
`tools/discovery.py` (2 sites) now each have an explicit
`except FabricNotFoundError: raise` *before* their surrounding
`except Exception`, so it's re-raised, not treated as "non-fatal" like
everything else. `core/agent.py`'s `chat()` method has no broad
`except Exception` anywhere in its own body (only narrow
`json.JSONDecodeError`/`TypeError`/`KeyError`/`ValueError` catches
elsewhere in the file, none of which match `FabricNotFoundError`) — so it
now propagates all the way out of `BaseAgent.chat()` to host app code,
exactly what SDK-side ask #1 below called for.

**Still open:** asks #2–#5 below (an existence signal from
`create_fabric()` itself, backup/restore automation, a lifecycle hook,
clarifying in-flight background-job behavior) — `create_fabric()`
(`memory/client.py`) is unchanged, still just posts and returns raw JSON
with no "created vs. already existed" signal.

**Symptom:** if a user's fabric is deleted out-of-band (ops mistake, server
bug, storage incident) while the app process keeps running, nothing
observable happens. Every HippoDb call in a normal chat turn — discovery,
recall, the tool call itself, conversation logging — is individually
wrapped in its own local `try/except` inside the SDK that treats a 404 as
non-fatal and swallows it *before it ever reaches app code*. The turn
"succeeds," degraded: no personalization, no memory, and the user
experiences it as the agent quietly forgetting them — not as an error. This
repeats on every message for that user until the process is restarted (the
per-process session cache has no eviction/TTL), and even then the restart
only lets new calls succeed again — the lost fabric's data (preferences,
history, learned patterns) is gone, not restored.

- **SDK-side (file upstream, not fixable here — priority order from the
  original report):**
  1. ✅ **Fixed in `1.3.0`** — a typed `FabricNotFoundError` now actually
     propagates out of `BaseAgent.chat()` / `ToolRegistry.execute()` /
     `ToolDiscovery.discover()` instead of being swallowed as "non-fatal"
     at every internal layer. This was the fix that mattered most —
     everything else below is secondary now that this failure mode is no
     longer invisible by construction.
  2. Still open — typed exception / explicit existence signal from `create_fabric()`
     itself, so "recreated after apparent deletion" is distinguishable from
     "created for the first time" and from "the call failed for an
     unrelated reason."
  3. Document and/or automate a backup cadence for fabrics — `backup_create`/
     `backup_restore`/`backup_list` already exist on `HippoClient` but
     nothing in the SDK's own lifecycle calls them, and there's no
     guidance on when a host app should.
  4. A lifecycle hook for fabric creation events (`on_fabric_created(name,
     was_preexisting)`), so a host app can alert/restore without
     reimplementing existence checks itself.
  5. Clarify behavior of in-flight background jobs (consolidation,
     identity-check) against a fabric that's deleted/recreated mid-flight.
- **Cradle-side — implemented before `1.3.0`, deliberately narrow scope (no
  backup/restore, no data recovery — data loss is accepted, not solved):**
  - **Implemented in the reference runtime (2026-10-06):** since
    `FabricNotFoundError` now genuinely propagates out of `BaseAgent.chat()`
    (see SDK-side ask #1 above), `agent/runtime/session.py:run_turn` catches
    it around the turn, recreates the fabric, marks it for re-seeding on the
    next turn, and tells the person to send the message again — closing the
    "still an open gap" case below without waiting for the user's next
    login. Any replacement handler should keep this.
  - What was already done, independent of the above: re-run the
    check-or-create step outside
    the chat path entirely, at the two points a user's fabric connection is
    (re-)established — `POST /api/register` (new user) and, as of this
    change, **`POST /api/login`** (returning user). `scripts/seed_load.run()`
    now starts with `client.ensure_fabric(fabric_name)` — the real adapter's
    `ensure_fabric` calls `HippoClient.create_fabric()` and swallows the
    "already exists" failure, the same idiom `AgentRunner._initialize()`
    already uses internally. Calling `create_fabric()` on an existing,
    intact fabric is a cheap no-op; calling it on a deleted one silently
    recreates it (empty) and the rest of `run()` reseeds domain concepts —
    same shape as a brand-new user.
  - **Deliberately not a fix for data loss.** If a fabric is deleted, the
    user's history/preferences/learned patterns are gone regardless — this
    mechanism only makes sure the *app keeps working* (a fresh, empty
    fabric) instead of silently degrading forever. Backup/restore was
    considered and explicitly rejected as out of scope for this change —
    see "Considered and rejected" below.
  - **Closed in the reference runtime:** a fabric deleted *while a
    session is already cached mid-process* used to be uncatchable until
    that user's next login, since nothing propagated. Now that
    `FabricNotFoundError` does propagate, the reference runtime catches it
    around `chat()` and recreates the fabric on the spot (see above).
  - The ops-log-monitoring signal is still worth knowing regardless:
    `memory.client` logs a `WARNING` line (`<- 404 .../fabrics/<name>/...`)
    for every failed call, if you want visibility into how often this is
    actually firing.

### 4. `BaseAgent.history` is one unbounded, un-scoped list for the process's whole lifetime

**✅ Fixed in `1.3.0`.** Confirmed by reading `core/agent.py` in full, not
just checking for a keyword: history is now
`self._conversations: dict[str, list[list[dict]]]` — keyed by
`conversation_id`, each turn stored as its *full* message list (including
`tool_use`/`tool_result` blocks, not just final prose — the module's own
comment explains this exact rationale: storing only final prose "meant a
replayed history looked like a plain transcript, and the model imitated
its own 'transcript → prose summary' shape instead of showing it actually
called tools"). `history_window` (constructor param, default `20`) caps
each conversation's turn count via `_trim_turns()`, oldest evicted first.
`chat(user_message, conversation_id=None)` now takes `conversation_id`
directly; omitting it uses one implicit default conversation, so existing
single-conversation callers need no change. The old `agent.history`
property still works (getter/setter, backed by the default conversation's
slot) for backward compatibility — new code should pass `conversation_id`
explicitly instead. All three original asks (per-conversation scope,
configurable cap, tool calls recorded not just prose) are addressed.

**Cradle's own `backend/agent/chat.py` reference stub updated** to pass
`conversation_id=user_id` in its example `_SdkHandlerImpl.respond()` —
without that, a project copying the old reference shape verbatim would
still reproduce this exact bug despite the SDK fix, since `chat()` still
defaults to one shared conversation when the caller doesn't pass an id.

**Original symptom (pre-`1.3.0`), still worth knowing for any project on
an older pin:** any project keeping a single long-lived `BaseAgent`
without passing distinct ids degraded the same way as history grew — the
LLM's context included every prior turn ever handled by that instance,
tool calls invisible, and in per-user fabric mode one user's prior
messages could be present in the message list sent to the LLM during
another user's turn.

### 5. `ToolDiscovery._find_tools()`'s typed pass only runs if the untyped pass already succeeded

**✅ Fixed in `1.3.0`.** Confirmed by reading `tools/discovery.py` in full —
the method's own docstring now states the fix directly: Phase 2 (THINK)
"Runs unconditionally, not only when Phase 1 found a hit," and explains
why, citing the exact symptom this doc already documented ("Gating Phase 2
on that outcome made a real business tool silently undiscoverable from
that point on"). When Phase 1 (the untyped `search()` pass) finds at least
one `TOOL` hit, Phase 2 still seeds from it (`about=tool_names[0]`) as
before; when Phase 1 finds nothing, Phase 2 now seeds itself from the
message's own keywords instead (`tags=keywords, tag_seed=True`, still
`types=["TOOL"]`) rather than skipping — exactly the fallback path this
doc's SDK-side ask called for.

**Original symptom (pre-`1.3.0`), still worth knowing for any project on
an older pin:** once a fabric accumulated enough textually similar
non-`TOOL` content, `search()`'s untyped top-k could fill entirely with
non-`TOOL` hits, the typed pass never ran, and a discovery-gated custom
business tool became permanently undiscoverable from that point on — with
zero warning, the LLM just stopped being offered the tool.

**Cradle-side mitigation (still a reasonable belt-and-braces default,
`1.3.0` or not):** any business tool that must not silently disappear can
still be marked always-on instead of discovery-gated (see root `CLAUDE.md`'s
tool-loading tiers) — always-on tool schemas are sent every turn
regardless of what `_find_tools()` returns.

### 6. `HippoClient` takes no API key on `1.3.0`

**Mitigated in Cradle; fixed in `2.0.0`.** `HippoClient(base_url, fabric)` builds its httpx
client with no headers and has no parameter for a key, while the hosted engine answers
`401 missing_credential` to any call without one. Cradle opens every client through
`agent/hippo.py` `open_client`, which sets `Authorization: Bearer <HIPPODB_API_KEY>` on the
client's private `_client` when the key is set (`CRADLE-DECISIONS.md` #109); a test fails if
anything in `agent/` or `scripts/` builds a `HippoClient` directly. `2.0.0`'s `HippoClient`
takes `api_key` (falling back to the `HIPPODB_API_KEY` environment variable — which Cradle's
settings, read from `backend/.env`, do not set) and sends the same header: on that bump,
pass `api_key` in `open_client` and drop the header line.

### Not an issue: a HippoDb search before a tool's first call in a turn

`ToolRegistry.execute` (`hippodb_agent/tools/registry.py`) runs **recall-before-act**:
before a business tool's first call in a turn it searches the seat's fabric for `RULE`
concepts — by the tool's name, then by a query built from the tool's name, description
and input — and shows the model any that apply. So each such call costs one or two
HippoDb searches, logged as semantic searches whose query is the tool's description;
the document tools (`search_documents`, `read_document`) included. It is deliberate — a
rule the agent learned about a tool is applied when it uses it — so Cradle leaves it on
(`CRADLE-DECISIONS.md` #108).

### Considered and rejected: backup/restore automation

An earlier pass over this issue also proposed a scheduled `backup_create()`
job plus an interim per-user `stats()`-based detection loop, using
`HippoClient.backup_create()`/`backup_restore()`/`backup_list()`/
`list_fabrics()` (all confirmed real and unchanged in `1.2.3`). **Explicitly
rejected** — not because it doesn't work, but because it solves a problem
Cradle decided not to take on: recovering lost data. The check-or-create
approach above is sufficient for "keep the app working"; don't resurrect the
backup/restore idea unless a future decision explicitly reopens data-loss
recovery as a goal.

---

## Timeout-wrap the SDK boundary

The reference runtime applies this (`agent/runtime/session.py`:
`open_session` and `run_turn`, bounded by `SDK_INIT_TIMEOUT_S`,
`CHAT_TURN_TIMEOUT_S` and, for agent seats, `SEAT_RUN_TIMEOUT_S`); keep it in
any replacement. It's the concrete Cradle-side mitigation for issue #2 above,
and it bounds the worst case of #1 as a side effect. The shape:

```python
import asyncio

SDK_INIT_TIMEOUT_S = 45   # session build: AgentRunner._initialize()
CHAT_TURN_TIMEOUT_S = 60  # BaseAgent.chat() / chat_with_image()

class _SdkHandlerImpl:
    async def _build_session(self, user_id: str | None) -> Session:
        try:
            return await asyncio.wait_for(
                self._runner.initialize(...), timeout=SDK_INIT_TIMEOUT_S
            )
        except TimeoutError:
            raise RuntimeError(
                "Timed out setting up your session — please try again."
            ) from None

    async def respond(self, text: str, user_id: str | None) -> AsyncIterator[str]:
        session = self._sessions.get(user_id) or await self._build_session(user_id)
        try:
            reply = await asyncio.wait_for(
                session.agent.chat(text), timeout=CHAT_TURN_TIMEOUT_S
            )
        except TimeoutError:
            yield "Sorry — that's taking longer than expected. Please try again."
            return
        yield reply
```

A hung `AgentRunner._initialize()` or `BaseAgent.chat()` call then fails
*that one request* with a friendly message instead of hanging the
connection (and, in the SSE/WS case, the frontend) forever. Make the two
timeouts configurable (e.g. `settings.sdk_init_timeout_s` /
`settings.chat_turn_timeout_s`) rather than hardcoded constants once you're
wiring this for real — the values above are starting points, not
requirements.

**Second, complementary mitigation — `litellm.request_timeout`.** The
`asyncio.wait_for` wrap above bounds the *whole* `chat()` call (all rounds,
all tool calls). It does nothing about a single LLM round inside that call
hanging on its own — that's a lower layer, inside `litellm.acompletion()`
(which `LlmClient` wraps), and `asyncio.wait_for` around the outer call still
eventually fires in that case, just later than you'd like if `litellm`'s own
default is much larger than your outer timeout. `litellm.request_timeout` is
a public module-level setting on the separate `litellm` PyPI package (a
dependency of `hippodb-agent-sdk`, not part of the pinned package itself, so
setting it is ordinary configuration, not vendoring or patching a dependency)
— confirmed by reading the installed `litellm_core_utils/completion_timeout.py`:
its resolver checks, in order, a per-call `timeout` kwarg, then a per-call
`request_timeout` kwarg, then `litellm.request_timeout` (the module-level
global), and only falls back to a hardcoded `600` seconds if none of those are
set. Set it once, at handler construction time:

```python
import litellm
litellm.request_timeout = settings.llm_call_timeout_s
```

**Be honest with yourself about what this does and doesn't fix.** It does not
make a stalled LLM round retry or self-heal — it just turns what would
otherwise be an up-to-600-second silent hang into a clean, fast failure (a
normal SSE error event, or whatever your `except` around the `litellm` call
raises) within your configured timeout instead. Use it alongside the
`asyncio.wait_for` wrap above, not as a replacement for it — the two catch
hangs at different layers (one LLM round vs. the whole multi-round `chat()`
call, including tool execution time between rounds).

---

## Streaming (`hippodb-agent-sdk>=1.2.4`)

**Verified 2026-09-11 against a pre-release local build of `1.2.4`**
(`hippodb_agent_sdk-1.2.4-py3-none-any.whl`, not yet published to PyPI at
the time of this note — re-verify against whatever's actually installed
once it is, and bump the pin deliberately per "Bumping the SDK version" in
`CLAUDE.md`; don't assume this note stays accurate across further releases).
Verified two ways: diffing the installed source against the prior build,
and running it live — a `LlmClient.chat_stream()` call against a mocked
LLM response, and a full `BaseAgent(enable_streaming=True)` turn with an
`event_queue` attached, confirming the reply arrives as multiple
`"text_delta"` events that concatenate to the exact final text, and that
it's fully backward-compatible (default off, silently falls back to the
old blocking call with no queue attached).

**What changed:** `LlmClient` gained `chat_stream()` — an async-generator
counterpart to `chat()` that wraps `litellm.acompletion(stream=True)` and
yields a `StreamChunk` per text fragment as it arrives, then a final
`StreamChunk` carrying the same `LlmResponse` shape `chat()` returns.
`BaseAgent` gained an `enable_streaming: bool = False` constructor param
(also exposed as `AgentSettings.enable_streaming` / `ENABLE_STREAMING` if
you use `AgentRunner`, which Cradle's reference wiring doesn't — see
below) — when true **and** the host app has attached an `asyncio.Queue` to
`agent.event_queue`, each LLM round relays its text live via
`{"type": "text_delta", "round": N, "delta": "..."}` events on that queue
instead of only returning the complete string once the whole turn (all
rounds, all tool calls) finishes. With no queue attached, it silently
falls back to the exact original blocking call — this flag is always safe
to leave on.

**Skipping `AgentRunner` also means `index_tools()` is never called for you.**
`ToolDiscovery.index_tools()` is only ever invoked from `AgentRunner._initialize()`
(confirmed by reading `core/runner.py` — it's the only call site in the package
outside an unrelated codegen path) — never from `BaseAgent` itself. Since Cradle's
reference wiring builds `BaseAgent` directly and skips `AgentRunner` (see above),
nothing in that wiring ever calls `index_tools()` on the fabric it touches. A
custom, non-`memory_`-prefixed business tool registered
through this wiring is correctly scoped (visible to the registry) but permanently
invisible to THINK-based discovery — `ToolDiscovery._find_tools()` (issue #5 above)
can only surface a tool that's been indexed as a `TOOL`-type concept, and nothing
does that indexing here — until something calls `index_tools()` manually. **A
project using this wiring must call `discovery.index_tools()` itself, once per
turn**, e.g. inside its own `respond()`/chat handler before dispatching to the
agent. This is safe to do unconditionally: `index_tools()` is idempotent and
self-cached per `(base_url, fabric)` for the process's lifetime (the
`_indexed_fabrics` cache from fix #1 above), so calling it every turn costs one
cache-hit check after the first call for a given fabric, not a re-index.

**Cradle wiring:** `backend/agent/settings.py`'s `Settings.enable_streaming`
(env: `ENABLE_STREAMING`, see `backend/.env.example`) is passed straight
through to `BaseAgent(..., enable_streaming=settings.enable_streaming)` —
`agent/runtime/session.py:_stream` is the reference: it attaches the queue
and drains it while `agent.chat()` runs (setting the flag alone does nothing
without this half). The AG-UI endpoints
(`agent/routes/agui_routes.py`, `CRADLE-DECISIONS.md` #112) need no changes —
they relay whatever `respond()` yields as `TEXT_MESSAGE_CONTENT` events;
streaming just means more, smaller pieces instead of one at the end. The
queue is read with streaming off too, for the tool events the person sees.

**Combining with the timeout wrap above:** the drain-loop pattern replaces
the plain `await session.agent.chat(text)` line in the timeout-wrap
example — wrap the `chat_task` itself (not the polling loop) in the same
`asyncio.wait_for(..., timeout=CHAT_TURN_TIMEOUT_S)`, so a hung turn still
times out even while streaming, and any fragments already yielded before
the timeout stay yielded (the user sees a partial reply followed by the
"taking longer than expected" message, rather than losing the partial
output).
