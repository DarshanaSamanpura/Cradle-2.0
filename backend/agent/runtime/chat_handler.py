"""The reference chat handler — a person talking to their agent, or their memory.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §6 ("chat is how a person
works *with* their own agents"), CRADLE-DECISIONS.md #13, #45 and
docs/protocols/SDK-LINKAGE.md.

With a target, the agent's principal is rebuilt from the database on every turn
through ``AgentAdapter`` — so a delegation revoked a moment ago is gone from
this turn's tools — and every tool call runs as the agent, never as the person
talking to it. Sessions are kept per fabric, rebuilt when the agent's tools
change, and the oldest is dropped beyond ``_MAX_SESSIONS``.

The Screen Assistant (CRADLE-DECISIONS.md #99) has a session per person and open
form — one memory, turns in parallel — none of which writes the shared conversation
log. Each of its turns reads the person's screen as data. On a declared form the
person may open (#101) it has that form's tools it was delegated, its memory and
``fill_form`` — nothing else, every call checked against that list again — and a
fill is a ``fill`` event streamed beside the text (#100). Anywhere else it only helps.
Every chat run records who asked.
"""

from __future__ import annotations

import asyncio
import logging
from collections import OrderedDict
from collections.abc import AsyncIterator
from dataclasses import dataclass, replace
from typing import Any, cast

from agent.authz import compute
from agent.authz.permissions import Permissions
from agent.chat import RAISED, ChatRun, ChatTarget, Refusal, StreamEvent
from agent.fabric import resolve_fabric_name
from agent.runtime import consult_tool, document_tools
from agent.runtime.embeddings import build_embedder
from agent.runtime.fill_tool import FillForm
from agent.runtime.prompts import buddy_prompt, personal_prompt, screen_prompt, seat_prompt
from agent.runtime.seat_context import FormLessons, ScreenContext, SeatContext
from agent.runtime.session import (
    TIMED_OUT,
    AgentSession,
    SessionSpec,
    Turn,
    open_session,
    run_turn,
)
from agent.runtime.tools import GatedTool
from agent.screens import description, fills, forms
from agent.seats import buddies, control, runs
from agent.settings import Settings
from agent.toolkits.adapter import AgentUnavailable, ToolResult

log = logging.getLogger(__name__)

_MAX_SESSIONS = 256


class _Acting:
    """The agent's principal for the current turn; tool calls read it at call time.
    With ``only``, a call to any other tool is refused before the gate."""

    def __init__(self, adapter: Any, only: frozenset[str] | None = None) -> None:
        self.adapter = adapter
        self.principal: Any = None
        self.only = only

    def call(self, name: str, arguments: dict[str, Any]) -> Any:
        if self.only is not None and name not in self.only:
            return ToolResult(ok=False, error="not_permitted",
                              detail=f"{name} is not one of this form's tools")
        return self.adapter.call(self.principal, name, arguments)


class SdkChatHandler:
    name = "sdk"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._embedder = build_embedder(settings)
        self._sessions: OrderedDict[str, tuple[AgentSession, _Acting | None]] = OrderedDict()

    async def respond(self, text: str, user_id: str | None, target: ChatTarget | None = None,
                      chat_run: ChatRun | None = None,
                      ) -> AsyncIterator[str | StreamEvent]:
        principal: Any = None
        try:
            if target is None:
                session = await self._personal(user_id)
            elif target.screen is not None:
                session, principal = await self._screen(target, user_id)
            else:
                session, principal = await self._seat(target)
        except AgentUnavailable as err:
            yield Refusal(f"This agent cannot act right now: {err}.", "unavailable")
            return
        except TimeoutError:
            log.exception("building the agent session timed out")
            yield Refusal(TIMED_OUT, "timeout")
            return
        history_key = _history_key(user_id, target, chat_run)
        if target is None:
            async for chunk in run_turn(session, self._settings, Turn(text, history_key)):
                yield chunk
            return
        if target.screen is not None:
            turn = _screen_turn(text, history_key, target, user_id)
        elif target.consult is not None:
            turn = self._consulting_turn(text, history_key, target, (user_id, chat_run))
        else:
            turn = Turn(text, history_key)
        asked = _Asked(user_id, chat_run)
        async for chunk in self._seat_turn(session, target, principal, turn, asked):
            yield chunk

    async def _seat_turn(self, session: AgentSession, target: ChatTarget, principal: Any,
                         turn: Turn, asked: _Asked) -> AsyncIterator[str | StreamEvent]:
        """A turn with an agent seat, recorded as one of its runs (#89) with who
        asked (#99) and its AG-UI thread and run (#112), and refused before any model
        call at its compute budget (#90)."""
        thread = asked.chat_run
        meter = await asyncio.to_thread(runs.start, runs.RunStart(
            target.seat_id, "chat", requested_by=asked.user_id,
            agui_thread_id=thread.thread_id if thread else None,
            agui_run_id=thread.run_id if thread else None,
            agui_message_id=thread.message_id if thread else None))
        meter.principal = principal
        ended = "failed"
        try:
            stop = await asyncio.to_thread(control.stopped, target.seat_id)
            over = None if stop is not None else await asyncio.to_thread(
                compute.exhausted, target.seat_id, getattr(meter.principal, "permissions", None))
            if stop is not None:
                meter.refused_why = "stopped"
                yield Refusal(control.says(stop), "stopped")
            elif over is not None:
                await asyncio.to_thread(runs.refuse_for_compute, meter, over)
                yield Refusal(compute.STOPPED, "budget")
            else:
                async for chunk in run_turn(session, self._settings, Turn(
                        turn.text, turn.history_key, meter=meter, bind=turn.bind,
                        outbox=turn.outbox)):
                    yield chunk
                if meter.raised:
                    yield StreamEvent(RAISED, {"items": list(meter.raised)})
            ended = runs.outcome(meter)
        finally:
            await asyncio.to_thread(runs.finish, meter, ended)

    def _consulting_turn(self, text: str, history_key: str, target: ChatTarget,
                         asked: tuple[str | None, ChatRun | None]) -> Turn:
        """A buddy's turn sent from a screen: it may consult the Screen Assistant
        once, which answers with the person's own words and screen, as them, in the
        buddy's thread and run (#115)."""
        user_id, chat_run = asked
        consult = target.consult
        assert consult is not None and consult.screen is not None  # nosec B101 — caller checked

        def ask(message: str) -> AsyncIterator[str | StreamEvent]:
            return self.respond(message, user_id, consult, chat_run)

        scope = consult_tool.ConsultScope(ask, text)
        open_form = consult.screen.form
        form = (f", with the form \"{open_form.title}\" open"
                if open_form is not None and open_form.title else "")
        said = (f"(Sent from the screen \"{consult.screen.page}\"{form}. You cannot see it; "
                f"{consult_tool.NAME} can, and can fill a form open there.)\n{text}")
        return Turn(said, history_key, bind=lambda: consult_tool.bind(scope),
                    outbox=scope.outbox)

    async def _personal(self, user_id: str | None) -> AgentSession:
        fabric = resolve_fabric_name(self._settings, user_id)
        cached = self._get(f"fabric:{fabric}")
        if cached is not None:
            return cached[0]
        session = await open_session(self._settings, SessionSpec(fabric, personal_prompt()))
        self._put(f"fabric:{fabric}", session, None)
        return session

    async def _seat(self, target: ChatTarget) -> tuple[AgentSession, Any]:
        """The seat's session, and its agent resolved for this turn — a buddy acting
        for its person, in the seat they act in now (#114)."""
        principal = await asyncio.to_thread(target.adapter.principal, target.agent_id)
        if target.buddy:
            principal = buddies.for_person(principal, target.requester)
        allowed = target.adapter.tools(principal)
        reading = await document_tools.for_seat(target.seat_id, self._embedder)
        if target.buddy:  # its one way to another agent (#115); says why when it cannot
            reading = [*reading, consult_tool.AskScreenAssistant()]
        key = f"seat:{target.seat_id}"
        cached = self._get(key)
        if cached is not None and cached[0].tool_names == frozenset(
                [t.name for t in allowed] + [t.name for t in reading]):
            session, acting = cached[0], cast(_Acting, cached[1])  # seat keys always carry one
        else:
            acting = _Acting(target.adapter)
            tools = [*(GatedTool(t, acting.call) for t in allowed), *reading]
            context = SeatContext(lambda: acting.principal, acting.adapter.tools)
            prompt = (buddy_prompt if target.buddy else seat_prompt)(target.title, target.job)
            session = await open_session(self._settings, SessionSpec(
                target.fabric, prompt, tools, context=context))
            self._put(key, session, acting)
        acting.principal = principal
        return session, principal

    async def _screen(self, target: ChatTarget, user_id: str | None,
                      ) -> tuple[AgentSession, Any]:
        """The person's own session on the Screen Assistant for the open form: on a
        declared form, the form's tools both the seat and the person may use, always
        on, and ``fill_form``; help only otherwise. It acts for the person — every
        call reads only what they may see (#104). Its memory; no
        ``discover_more_tools``; no shared conversation log."""
        principal = screen_principal(
            await asyncio.to_thread(target.adapter.principal, target.agent_id),
            target.requester)
        form = forms.get(target.form_id) if target.form_id else None
        allowed = ([t for t in target.adapter.tools(principal) if t.name in form.tools]
                   if form is not None else [])
        reading = await document_tools.for_seat(target.seat_id, self._embedder)
        names = frozenset([t.name for t in allowed] + [t.name for t in reading]
                          + ([FillForm.name] if form else []))
        key = f"screen:{target.seat_id}:{user_id}:{form.id if form else ''}"
        cached = self._get(key)
        if cached is not None and cached[0].tool_names == names:
            if cached[1] is not None:
                cached[1].principal = principal
            return cached[0], principal
        acting = _Acting(target.adapter, frozenset(form.tools) if form else frozenset())
        acting.principal = principal
        session = await open_session(self._settings, SessionSpec(
            target.fabric, screen_prompt(target.title, target.job,
                                         form.title if form else None),
            [*(_always_on(GatedTool(t, acting.call)) for t in allowed),
             *([FillForm()] if form else []), *reading],
            context=ScreenContext(
                lambda: acting.principal, forms.all_tools, form.tools if form else (),
                FormLessons(target.seat_id, form.id, form.title) if form else None,
                keys=("access", "memory", "lessons") if form else ("access", "memory"),
                seat_id=target.seat_id),
            log_conversations=False, discover_more=False))
        self._put(key, session, acting)
        return session, principal

    def _get(self, key: str) -> tuple[AgentSession, _Acting | None] | None:
        cached = self._sessions.get(key)
        if cached is not None:
            self._sessions.move_to_end(key)
        return cached

    def _put(self, key: str, session: AgentSession, acting: _Acting | None) -> None:
        self._sessions[key] = (session, acting)
        self._sessions.move_to_end(key)
        while len(self._sessions) > _MAX_SESSIONS:
            self._sessions.popitem(last=False)


@dataclass(frozen=True)
class _Asked:
    """Who asked, and in which AG-UI thread and run (None from the legacy stream)."""

    user_id: str | None
    chat_run: ChatRun | None


def _history_key(user_id: str | None, target: ChatTarget | None,
                 chat_run: ChatRun | None) -> str:
    """The conversation the agent's short-term memory continues: the person's with
    this agent, and within it the AG-UI thread — scoped here, on the server, so a
    thread id another person uses is never theirs (CRADLE-DECISIONS.md #112)."""
    key = (user_id or "default") if target is None else f"{user_id}:{target.seat_id}"
    return key if chat_run is None else f"{key}:{chat_run.thread_id}"


def screen_principal(agent: Any, requester: Any) -> Any:
    """The Screen Assistant acting for the person asking: only what both may do,
    the audit naming them (CRADLE-DECISIONS.md #104). Nobody asking — nothing."""
    if requester is None:
        return replace(agent, permissions=Permissions(on_behalf_only=True))
    return agent.for_person(requester)


def _always_on(tool: GatedTool) -> GatedTool:
    """A form's tool is sent every turn: discovery never decides a form turn's tools."""
    tool.always_on = True
    return tool


def _screen_turn(text: str, history_key: str, target: ChatTarget,
                 user_id: str | None) -> Turn:
    """A screen turn: the screen rendered as data before the message and, on a
    declared form, its title first — so recall starts from the form — and the fill
    scope ``fill_form`` reads and the outbox it queues into."""
    screen = target.screen
    if screen is None:
        return Turn(text, history_key)
    message = description.render(screen, text)
    form = forms.get(target.form_id) if target.form_id else None
    if form is None or screen.form is None or user_id is None:
        return Turn(message, history_key)
    scope = fills.FillScope(target.seat_id, user_id, screen.form, frozenset(form.fields))
    return Turn(f"On the form \"{form.title}\" ({form.id}).\n{message}", history_key,
                bind=lambda: fills.bind(scope), outbox=scope.outbox)
