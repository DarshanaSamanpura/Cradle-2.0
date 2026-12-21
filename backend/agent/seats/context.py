"""The case an agent seat's run is working on — for platform tools that act on it.

DERIVED FROM CRADLE-DECISIONS.md #69. The seat runtime sets it around each run;
``ask_owner`` ties a question to it when the model names no case, and
``wait_for_outside_reply`` waits on it. Outside a run it is None.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_case: ContextVar[str | None] = ContextVar("seat_case", default=None)


def current_case() -> str | None:
    """The case the current seat run was woken for, or None outside a run."""
    return _case.get()


@contextmanager
def working_on(case_ref: str) -> Iterator[None]:
    token = _case.set(case_ref)
    try:
        yield
    finally:
        _case.reset(token)
