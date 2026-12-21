"""One agent, bound to one HippoDb fabric, and one turn through it.

DERIVED FROM docs/protocols/SDK-LINKAGE.md (timeouts, ``index_tools`` once per
turn, ``FabricNotFoundError``), docs/protocols/LOGGING.md and CLAUDE.md →
"Memory" (``manifest_fn`` so ``conversation_log`` is written).

``open_session`` builds a ``BaseAgent`` directly — the SDK's ``AgentRunner``
would also register its ``os_*``/``calc_*`` tools and join a network, neither
of which a Cradle agent does. ``run_turn`` streams one turn and bounds it: a
hung SDK call ends that turn with a message, never the connection.
"""

from __future__ import annotations

import asyncio
import contextvars
import logging
from collections.abc import AsyncIterator, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from hippodb_agent.tools.base import BaseTool

from agent import business_time
from agent.authz import compute
from agent.chat import TOOL_ENDED, TOOL_STARTED, Refusal, StreamEvent
from agent.logging_config import log_req, log_res
from agent.runtime.llm import build_llm
from agent.runtime.metering import MeteredLlm
from agent.runtime.tools import sdk_tools
from agent.seats import control, runs
from agent.settings import Settings

log = logging.getLogger("hippodb.runtime")

TIMED_OUT = "Sorry — that's taking longer than expected. Please try again."
#: What a per-turn section reads when its provider failed (CRADLE-DECISIONS.md #86).
UNAVAILABLE = "(not available this turn)"
MEMORY_RECREATED = ("My memory store was missing and has just been recreated, so I may "
                    "have forgotten earlier context. Please send that again.")
# BaseAgent fills {manifest} with the fabric's memory summary each turn.
_MEMORY_BLOCK = "\n\n## What you remember\n{manifest}\n"
_seeded: set[str] = set()
_seeding: dict[str, asyncio.Task[None]] = {}  # the one seeding running per fabric


class Context(Protocol):
    """Fills the prompt's per-turn placeholders named in ``keys``: name -> text."""

    @property
    def keys(self) -> tuple[str, ...]: ...

    def __call__(self) -> Mapping[str, str]: ...


@dataclass(frozen=True)
class SessionSpec:
    """What makes one agent: its memory, its prompt, its gated tools, its model."""

    fabric: str
    prompt: str
    tools: list[BaseTool] = field(default_factory=list)
    model: str = ""  # empty = the agent default (routing or MODEL)
    #: The prompt's per-turn sections, read from the database on every turn on a
    #: worker thread — ``{authority}`` for a seat (CRADLE-DECISIONS.md #86).
    context: Context | None = None
    #: False keeps the turns out of the fabric's shared ``conversation_log``: the
    #: Screen Assistant talks with everyone in a company, and one person's words
    #: must not be recalled into another's answer (CRADLE-DECISIONS.md #99).
    log_conversations: bool = True
    #: False leaves out ``discover_more_tools``: the agent has exactly ``tools`` and
    #: its memory — a Screen Assistant turn (CRADLE-DECISIONS.md #101).
    discover_more: bool = True


@dataclass(frozen=True)
class Turn:
    """One message through an agent. ``timeout`` 0 = ``CHAT_TURN_TIMEOUT_S``."""

    text: str
    history_key: str
    timeout: float = 0.0
    #: The run this turn is counted in, when the caller opened one outside the
    #: turn's own context — a chat turn (CRADLE-DECISIONS.md #89). A seat wake's
    #: run is already current.
    meter: runs.RunMeter | None = None
    #: Run in the turn's own context before it starts — binds what the turn's tools
    #: read, such as a screen turn's fill scope (CRADLE-DECISIONS.md #100).
    bind: Callable[[], object] | None = None
    #: Events the turn's tools queue for the stream, yielded beside the text as they
    #: appear.
    outbox: list[StreamEvent] | None = None


@dataclass
class AgentSession:
    agent: Any
    hippo: Any
    discovery: Any
    fabric: str
    tool_names: frozenset[str]
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    context: Context | None = None


async def ensure_fabric(hippo: Any, fabric: str) -> None:
    """Create the fabric if it is missing — a no-op when it exists."""
    log_req(log, "FABRIC_ENSURE", fabric)
    try:
        await hippo.create_fabric()
        log_res(log, "FABRIC_ENSURE", fabric, created=True)
    except Exception:  # the SDK's own idiom: create fails when the fabric exists
        log.debug("create_fabric(%s) refused — taken as already existing", fabric,
                  exc_info=True)
        log_res(log, "FABRIC_ENSURE", fabric, created=False)


async def _seed_once(settings: Settings, fabric: str) -> None:
    """Load the domain seed (AGENT.md §4) into a fabric the first time this process
    uses it; later turns skip it. A failure is logged and the turn goes on.

    One seeding per fabric at a time: an open that arrives while one runs waits
    for that one, and a build timeout cancels only the waiting, never the seeding,
    which is still recorded when it finishes (CRADLE-DECISIONS.md #83)."""
    if fabric in _seeded:
        return
    task = _seeding.get(fabric)
    if task is None or task.get_loop() is not asyncio.get_running_loop():
        task = asyncio.create_task(_seed(settings, fabric))
        _seeding[fabric] = task
        task.add_done_callback(lambda done: _forget(fabric, done))
    await asyncio.shield(task)


def _forget(fabric: str, done: asyncio.Task[None]) -> None:
    if _seeding.get(fabric) is done:
        del _seeding[fabric]


async def _seed(settings: Settings, fabric: str) -> None:
    from scripts import seed_load

    log_req(log, "SEED_LOAD", fabric)
    try:
        summary = await asyncio.to_thread(seed_load.run, settings, fabric=fabric)
        _seeded.add(fabric)
        log_res(log, "SEED_LOAD", fabric, loaded=summary.get("loaded"))
    except Exception:
        log.exception("seeding fabric %s failed; continuing unseeded", fabric)


async def _open(settings: Settings, spec: SessionSpec) -> AgentSession:
    from hippodb_agent.core.agent import BaseAgent
    from hippodb_agent.core.role import RoleConfig
    from hippodb_agent.tools.discovery import ToolDiscovery
    from hippodb_agent.tools.registry import ToolRegistry

    from agent.hippo import open_client
    from agent.role import PERSONA
    from agent.seed.anchors import ANCHORS

    hippo = open_client(settings.hippodb_url, spec.fabric, settings.hippodb_api_key)
    await ensure_fabric(hippo, spec.fabric)
    await _seed_once(settings, spec.fabric)
    registry = ToolRegistry()
    registry.register_many([*sdk_tools(spec.discover_more), *spec.tools])
    registry.bind_all(hippo=hippo)
    registry.bind_hippo(hippo)
    # memory_anchor once there are anchors, and every tool its CustomTool marks
    # always-on — sent each turn instead of waiting for discovery to surface it.
    always_on = (["memory_anchor"] if ANCHORS else []) + [
        t.name for t in spec.tools if getattr(t, "always_on", False)]
    discovery = ToolDiscovery(hippo=hippo, registry=registry, extra_always_on=always_on)
    role = RoleConfig(name=PERSONA.name.lower(), display_name=PERSONA.name, tool_scopes=[""],
                      fabric=spec.fabric, system_prompt=spec.prompt + _MEMORY_BLOCK,
                      always_on_tools=always_on)
    agent = BaseAgent(role=role, registry=registry, llm=MeteredLlm(build_llm(settings, spec.model)),
                      manifest_fn=hippo.manifest, discovery=discovery,
                      enable_streaming=settings.enable_streaming)
    if not spec.log_conversations:
        # The SDK writes conversation_log whenever manifest_fn is set, and the
        # manifest is still wanted: switch off only the write (SDK-LINKAGE.md).
        agent._log_conversation_async = _not_logged
    return AgentSession(agent=agent, hippo=hippo, discovery=discovery, fabric=spec.fabric,
                        tool_names=frozenset(t.name for t in spec.tools), context=spec.context)


def _not_logged(*_args: Any, **_kwargs: Any) -> None:
    return None


async def open_session(settings: Settings, spec: SessionSpec) -> AgentSession:
    """Build the agent, bounded by ``SDK_INIT_TIMEOUT_S``."""
    return await asyncio.wait_for(_open(settings, spec), timeout=settings.sdk_init_timeout_s)


def _drain(outbox: list[StreamEvent] | None) -> list[StreamEvent]:
    if not outbox:
        return []
    events = list(outbox)
    outbox.clear()
    return events


def _said(event: dict[str, Any]) -> str | StreamEvent | None:
    """What of one SDK event goes on the stream: its text, and which tool started
    and whether it worked — the tool's name only, never its arguments or result
    (the SDK's own status line quotes arguments; CRADLE-DECISIONS.md #112)."""
    kind = event.get("type")
    if kind == "text_delta":
        return str(event["delta"])
    if kind == "tool_start":
        return StreamEvent(TOOL_STARTED, {"name": str(event.get("tool", ""))})
    if kind == "tool_result" and "tool" in event:
        return StreamEvent(TOOL_ENDED, {"name": str(event["tool"]),
                                        "ok": not event.get("is_error", False)})
    return None


async def _stream(session: AgentSession, turn_in: Turn,
                  timeout: float) -> AsyncIterator[str | StreamEvent]:
    agent = session.agent
    context = contextvars.copy_context()
    if turn_in.meter is not None:
        context.run(runs.bind, turn_in.meter)
    if turn_in.bind is not None:
        context.run(turn_in.bind)
    turn = asyncio.get_running_loop().create_task(asyncio.wait_for(
        agent.chat(turn_in.text, conversation_id=turn_in.history_key), timeout=timeout),
        context=context)
    # The SDK's events are read in both modes — tool activity reaches the person
    # either way; without streaming the text is the turn's reply, sent at the end.
    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    agent.event_queue = queue
    try:
        while not turn.done() or not queue.empty():
            for queued in _drain(turn_in.outbox):
                yield queued
            try:
                event = await asyncio.wait_for(queue.get(), timeout=0.05)
            except TimeoutError:
                continue
            said = _said(event)
            if said is not None:
                yield said
        for queued in _drain(turn_in.outbox):
            yield queued
        reply = await turn  # re-raises what the turn raised, including its timeout
        if not agent.enable_streaming:
            yield reply
    finally:
        agent.event_queue = None


async def _fill_context(session: AgentSession) -> None:
    """Fill the prompt's per-turn placeholders: ``{current_time}`` and
    ``{business_timezone}`` (``prompts.NOW``), then the session's own sections. The
    SDK composes the system prompt from ``app_context`` on every turn, so a kept
    session never reads a stale time or a stale authority. A failing provider is
    logged and its sections read ``UNAVAILABLE``; the turn goes on."""
    context = getattr(session.agent, "app_context", None)
    if not isinstance(context, dict):
        return
    context.update(current_time=business_time.describe_now(),
                   business_timezone=business_time.zone_name())
    if session.context is None:
        return
    try:
        context.update(await asyncio.to_thread(session.context))
    except Exception:
        log.exception("the per-turn prompt sections for fabric %s failed", session.fabric)
        context.update(dict.fromkeys(session.context.keys, UNAVAILABLE))


async def run_turn(session: AgentSession, settings: Settings,
                   turn: Turn) -> AsyncIterator[str | StreamEvent]:
    """One turn: index the tools (cached per fabric), then stream the reply."""
    from hippodb_agent.exceptions import FabricNotFoundError

    async with session.lock:
        await _fill_context(session)
        log_req(log, "CHAT_TURN", session.fabric, history=turn.history_key)
        try:
            await asyncio.wait_for(session.discovery.index_tools(),
                                   timeout=settings.sdk_init_timeout_s)
            async for chunk in _stream(session, turn,
                                       turn.timeout or settings.chat_turn_timeout_s):
                yield chunk
            log_res(log, "CHAT_TURN", session.fabric, ok=True)
        except TimeoutError:
            log.exception("turn timed out on fabric %s", session.fabric)
            meter = turn.meter or runs.current()
            if meter is not None:
                meter.timed_out = True
            yield Refusal(TIMED_OUT, "timeout")
        except control.AgentStopped as stopped:
            meter = turn.meter or runs.current()
            if meter is not None:
                meter.refused_why = "stopped"
            yield Refusal(control.says(stopped.stop), "stopped")
        except compute.ComputeExhausted as stop:
            meter = turn.meter or runs.current()
            if meter is not None:
                await asyncio.to_thread(runs.refuse_for_compute, meter, stop.over)
            yield Refusal(compute.STOPPED, "budget")
        except FabricNotFoundError:
            log.exception("fabric %s vanished mid-session; recreating", session.fabric)
            _seeded.discard(session.fabric)
            await ensure_fabric(session.hippo, session.fabric)
            yield Refusal(MEMORY_RECREATED, "memory_recreated")
