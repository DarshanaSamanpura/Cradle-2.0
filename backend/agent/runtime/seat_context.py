"""The per-turn sections of an agent seat's prompt, read for the turn about to run.

DERIVED FROM CRADLE-DECISIONS.md #86, #87, #97 and #106. ``run_turn`` calls it on a worker
thread before every turn (``session.Context``), so a chat session kept between
messages reads its seat's authority and open loops as they are now, not as they
were when the session was built.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from agent.authz.principal import Principal
from agent.screens.access import describe_access
from agent.seats.briefing import briefing
from agent.seats.lessons import describe_form_lessons
from agent.seats.memory import describe_memory
from agent.tools import CustomTool


@dataclass(frozen=True)
class SeatContext:
    """``principal`` gives the agent acting now; ``tools`` what it is offered;
    ``case_ref`` the case the turn was woken for, whose loops are listed first."""

    principal: Callable[[], Principal]
    tools: Callable[[Principal], list[CustomTool]]
    case_ref: str | None = None
    keys: tuple[str, ...] = ("authority", "open_loops", "lessons", "memory")

    def __call__(self) -> dict[str, str]:
        principal = self.principal()
        return briefing(principal, self.tools(principal), self.case_ref)


@dataclass(frozen=True)
class FormLessons:
    """The Screen Assistant's per-turn section on a form: what people changed in
    that form's fills (CRADLE-DECISIONS.md #102)."""

    seat_id: str
    form_id: str
    form_title: str
    keys: tuple[str, ...] = ("lessons",)

    def __call__(self) -> dict[str, str]:
        return {"lessons": describe_form_lessons(self.seat_id, self.form_id, self.form_title)}


@dataclass(frozen=True)
class ScreenContext:
    """The Screen Assistant's per-turn sections: ``access`` — what the person asking
    may not see, from the permissions it acts with for them now (#105) — its own
    ``memory`` instructions when ``seat_id`` is given (#106), and, on a form, that
    form's ``lessons`` (#102)."""

    principal: Callable[[], Principal]
    tools: Callable[[], Sequence[CustomTool]]
    form_tools: tuple[str, ...] = ()
    lessons: FormLessons | None = None
    keys: tuple[str, ...] = ("access",)
    seat_id: str | None = None

    def __call__(self) -> dict[str, str]:
        said = {"access": describe_access(self.principal().permissions, self.form_tools,
                                          self.tools())}
        if self.seat_id is not None:
            said["memory"] = describe_memory(self.seat_id)
        return said | (self.lessons() if self.lessons is not None else {})
