"""Who a chat message is for — resolved before any stream starts.

Used by the AG-UI routes (``agui_routes.py``, CRADLE-DECISIONS.md #112). Each
checks its capability first, so a refusal, a vacant seat or a wrong mode is an HTTP
error, never a mid-stream one (#45).
"""

from __future__ import annotations

from fastapi import Request

from agent.authz import NotPermitted
from agent.chat import ChatTarget
from agent.routes.identity import get_principal
from agent.screens.description import ScreenDescription
from agent.services import agent_seats, buddies, screen
from agent.services.errors import Conflict, Invalid, NotFound, Refused
from agent.settings import Settings
from agent.toolkits.adapter import AgentAdapter


def seat(request: Request, authorization: str | None, settings: Settings,
         seat_id: str) -> ChatTarget:
    """The agent seat the caller is talking to — through ``org_agent:chat``."""
    if not settings.is_per_user:
        raise Invalid("agent seats exist only in per-user mode")
    principal = get_principal(request, authorization, settings)
    found = agent_seats.chat_target(principal, seat_id)
    return ChatTarget(seat_id=found["seat_id"], agent_id=found["agent_id"],
                      title=found["title"], job=found["job"], fabric=found["fabric_name"],
                      adapter=AgentAdapter(request.app.state.principals))


def buddy(request: Request, authorization: str | None, settings: Settings,
          screen_now: ScreenDescription | None = None) -> ChatTarget:
    """The caller's own buddy — through ``buddy:chat``. No access, or no buddy, is
    said in words the chat page shows as they are (#114). Sent from a screen, it
    carries the Screen Assistant to consult about it (#115) — when the person may ask
    it; otherwise the buddy answers alone."""
    if not settings.is_per_user:
        raise Invalid("buddies exist only in per-user mode")
    person = get_principal(request, authorization, settings)
    try:
        found = buddies.chat_with_my_buddy(person)
    except NotPermitted as refused:
        if refused.capability != buddies.CHAT:
            raise
        raise Refused(buddies.NO_ACCESS) from refused
    consult = None
    if screen_now is not None:
        try:
            consult = screen_assistant(request, authorization, settings, screen_now)
        except (Refused, NotPermitted, NotFound, Conflict):
            consult = None  # not set up, turned off or not theirs: the buddy answers alone
    return ChatTarget(seat_id=found["seat_id"], agent_id=found["agent_id"],
                      title=found["title"], job=found["job"], fabric=found["fabric_name"],
                      adapter=AgentAdapter(request.app.state.principals), requester=person,
                      buddy=True, consult=consult)


def screen_assistant(request: Request, authorization: str | None, settings: Settings,
                     screen_now: ScreenDescription) -> ChatTarget:
    """The caller's company's Screen Assistant — through ``org_screen_assistant:ask``."""
    if not settings.is_per_user:
        raise Invalid("the Screen Assistant exists only in per-user mode")
    person = get_principal(request, authorization, settings)
    try:
        found = screen.screen_target(person, screen_now.form.id if screen_now.form else None)
    except NotPermitted as refused:
        if refused.capability != screen.ASK:
            raise
        raise Refused(screen.NO_ACCESS) from refused  # in the panel's words (#105)
    return ChatTarget(seat_id=found["seat_id"], agent_id=found["agent_id"],
                      title=found["title"], job=found["job"], fabric=found["fabric_name"],
                      adapter=AgentAdapter(request.app.state.principals), screen=screen_now,
                      form_id=found["form_id"], requester=person)
