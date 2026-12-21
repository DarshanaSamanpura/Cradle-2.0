"""Running an approved proposal as the person who approved it. Private.

The capability is found by its key in the declarations and called with the
person's principal, so ``@requires`` checks *their* permissions and the audit
trail records *them* as the actor. Inside the decision's transaction the call
runs in a savepoint: a failure is undone on its own, and the decision around it
still records what happened. An outside call runs after the decision commits,
with no transaction at all (``_decisions.py``).
"""

from __future__ import annotations

import importlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from agent.authz import NotPermitted, Principal, SentToOwner, declarations
from agent.services.errors import Conflict, Invalid, NotFound, Refused
from agent.transactions import connection, in_unit_of_work

_EXPECTED = (NotPermitted, SentToOwner, Refused, NotFound, Conflict, Invalid, TypeError)


@dataclass(frozen=True)
class Outcome:
    ok: bool
    result: Any = None
    error: Exception | None = None

    @property
    def failure(self) -> str | None:
        return None if self.error is None else f"{type(self.error).__name__}: {self.error}"


def capability_function(key: str) -> Callable[..., Any]:
    """The loaded function declaring ``key``."""
    spec = declarations().get(key)
    if spec is None:
        raise NotFound("capability", key)
    target: Any = importlib.import_module(spec.module)
    for part in spec.function.split("."):
        target = getattr(target, part)
    if not callable(target):
        raise NotFound("capability", key)
    return target


def run_as_person(principal: Principal, capability: str, arguments: Mapping[str, Any],
                  ) -> Outcome:
    """Call ``capability`` with ``arguments`` as ``principal``. Expected refusals
    and argument mismatches come back as a failed outcome; anything else raises."""
    try:
        function = capability_function(capability)
        if not in_unit_of_work():
            return Outcome(ok=True, result=function(principal, **arguments))
        with connection().transaction():
            return Outcome(ok=True, result=function(principal, **arguments))
    except _EXPECTED as err:
        return Outcome(ok=False, error=err)
