"""Chat over AG-UI — one endpoint per kind of agent (CRADLE-DECISIONS.md #112).

Each takes an AG-UI ``RunAgentInput`` and answers with the run's AG-UI events as SSE:

- ``POST /api/agui/seat/{seat_id}`` — one of the caller's agent seats
  (``org_agent:chat``, #45);
- ``POST /api/agui/buddy`` — the caller's own buddy (``buddy:chat``, #114), working
  with what they may do in the seat they act in now; sent from a screen (``context``
  ``cradle.screen``), it may consult the Screen Assistant about it (#115);
- ``POST /api/agui/screen`` — the caller's company's Screen Assistant
  (``org_screen_assistant:ask``, #99), the screen description in ``context``
  ``cradle.screen`` (#100);
- ``POST /api/agui/agent`` — single-fabric mode only: the starter's one agent.

A seat run that raised inbox items the person may decide ends waiting on them, as
AG-UI interrupts; the thread's next run answers them in ``resume`` (#113,
``agent/agui/interrupts.py``). Only a seat — a buddy too — can wait on the person: the Screen
Assistant and the single-user agent refuse a ``resume``.

Per-user mode takes the token as ``Authorization: Bearer <jwt>``. Everything is
checked before the stream starts — a run over the size limits is a 413 or a 422
(``agent/agui/limits.py``), a malformed run or an unanswered interrupt a 422, a
refusal a 403, a seat not found a 404, a vacant one a 409 — so a stream, once
started, is a run.
"""

from __future__ import annotations

import asyncio

from ag_ui.core import Interrupt, RunAgentInput
from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import StreamingResponse

from agent.agui import http, interrupts, run_input
from agent.agui.events import WaitingOn, run_events
from agent.agui.limits import read_run
from agent.authz import Principal
from agent.chat import ChatHandler, ChatTarget
from agent.routes import chat_targets
from agent.routes.auth_routes import _require_user
from agent.routes.dependencies import get_handler, get_settings
from agent.routes.identity import get_principal
from agent.seats.runs import ChatThread
from agent.services.errors import Invalid
from agent.settings import Settings

#: The per-user endpoints — included where there is an organization.
router = APIRouter()
#: The single-fabric starter's endpoint.
single_router = APIRouter()


@router.post("/api/agui/seat/{seat_id}")
async def run_with_seat(
    seat_id: str,
    request: Request,
    run: RunAgentInput = Depends(read_run),  # noqa: B008 — FastAPI DI; read with a cap
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),  # noqa: B008 — FastAPI DI, not a real call
    handler: ChatHandler = Depends(get_handler),  # noqa: B008 — FastAPI DI, not a real call
) -> StreamingResponse:
    user_id = _require_user(settings, authorization).user_id
    turn = run_input.read(run)
    if turn.screen is not None:
        raise Invalid("a message about the screen goes to /api/agui/screen")
    target = chat_targets.seat(request, authorization, settings, seat_id)
    return await _seat_run(request, (user_id, get_principal(request, authorization, settings)),
                           target, turn, handler)


@router.post("/api/agui/buddy")
async def run_with_buddy(
    request: Request,
    run: RunAgentInput = Depends(read_run),  # noqa: B008 — FastAPI DI; read with a cap
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),  # noqa: B008 — FastAPI DI, not a real call
    handler: ChatHandler = Depends(get_handler),  # noqa: B008 — FastAPI DI, not a real call
) -> StreamingResponse:
    user_id = _require_user(settings, authorization).user_id
    turn = run_input.read(run)
    target = chat_targets.buddy(request, authorization, settings, turn.screen)
    assert target.requester is not None  # nosec B101 — chat_targets.buddy always sets it
    return await _seat_run(request, (user_id, target.requester), target, turn, handler)


async def _seat_run(request: Request, who: tuple[str, Principal], target: ChatTarget,
                    turn: run_input.AguiTurn, handler: ChatHandler) -> StreamingResponse:
    """A seat's run — an agent seat's or a buddy's: answers to what it waited on are
    applied first, and it ends waiting on what it raised (#113)."""
    user_id, person = who
    text = await asyncio.to_thread(interrupts.prepare, person, ChatThread(
        target.seat_id, user_id, turn.chat_run.thread_id), turn)
    return http.stream(request, run_events(
        handler.respond(text, user_id, target, turn.chat_run), turn.chat_run,
        _waiting_on(person)))


def _waiting_on(person: Principal) -> WaitingOn:
    async def waiting_on(item_ids: list[str]) -> list[Interrupt]:
        return await asyncio.to_thread(interrupts.waiting_on, person, item_ids)

    return waiting_on


@router.post("/api/agui/screen")
async def run_with_screen_assistant(
    request: Request,
    run: RunAgentInput = Depends(read_run),  # noqa: B008 — FastAPI DI; read with a cap
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),  # noqa: B008 — FastAPI DI, not a real call
    handler: ChatHandler = Depends(get_handler),  # noqa: B008 — FastAPI DI, not a real call
) -> StreamingResponse:
    user_id = _require_user(settings, authorization).user_id
    turn = _not_resuming(run_input.read(run))
    if turn.screen is None:
        raise Invalid(f"the Screen Assistant needs the screen, in context "
                      f"{run_input.SCREEN_CONTEXT}")
    target = chat_targets.screen_assistant(request, authorization, settings, turn.screen)
    return http.stream(request, run_events(
        handler.respond(_message(turn), user_id, target, turn.chat_run), turn.chat_run))


@single_router.post("/api/agui/agent")
async def run_with_agent(
    request: Request,
    run: RunAgentInput = Depends(read_run),  # noqa: B008 — FastAPI DI; read with a cap
    handler: ChatHandler = Depends(get_handler),  # noqa: B008 — FastAPI DI, not a real call
) -> StreamingResponse:
    turn = _not_resuming(run_input.read(run))
    if turn.screen is not None:
        raise Invalid("the single-user agent has no Screen Assistant")
    return http.stream(request, run_events(
        handler.respond(_message(turn), None, None, turn.chat_run), turn.chat_run))


def _not_resuming(turn: run_input.AguiTurn) -> run_input.AguiTurn:
    """A run here answers no interrupt: only a seat waits on the person (#113)."""
    if turn.resume:
        raise Invalid("nothing here waits for an answer")
    return turn


def _message(turn: run_input.AguiTurn) -> str:
    """The person's message — always there in a run that does not resume."""
    if turn.text is None:
        raise Invalid("a run needs the person's new message, last")
    return turn.text
