"""The correlation id — what ties every event from one request together.

DERIVED FROM docs/reference/AUTHORIZATION.md §7 ("Data in the body, enforced at
delivery").

A transfer that calls a debit and a credit capability emits three events. The
correlation id is what lets an auditor, or a Buddy, see them as one action
rather than three unrelated ones.

Set once per request by the HTTP middleware (``agent/routes/correlation.py``),
and by the outermost capability call when nothing set one — so code calling
capabilities outside a request (a script, a tool) is still correlated, and a
nested capability never starts a correlation of its own.

A ``ContextVar`` rather than a parameter: unlike the principal, forgetting it
fails *safe* — an uncorrelated event is still a complete, authorized record —
so it does not earn a place in every service signature.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_current: ContextVar[str | None] = ContextVar("cradle_correlation_id", default=None)

# What an inbound X-Request-ID may look like. Correlation is not a security
# boundary, but the value lands in every audit row, so it is kept to a shape
# that cannot carry anything else.
_ACCEPTABLE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def current() -> str | None:
    return _current.get()


def acceptable(value: str | None) -> bool:
    return value is not None and bool(_ACCEPTABLE.match(value))


@contextmanager
def scope(correlation_id: str | None = None) -> Iterator[str]:
    """Join the current correlation, or start one for the duration of the block.

    ``correlation_id`` starts that id instead of a fresh one, when nothing is
    active yet — how an HTTP request adopts a well-formed ``X-Request-ID``.
    """
    active = _current.get()
    if active is not None:
        yield active
        return
    chosen = correlation_id if correlation_id and acceptable(correlation_id) else str(uuid.uuid4())
    token = _current.set(chosen)
    try:
        yield chosen
    finally:
        _current.reset(token)
