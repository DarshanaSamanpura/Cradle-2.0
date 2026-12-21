"""Domain exceptions shared across services.

Services raise these, never ``HTTPException``: the same function is called from
HTTP routes and agent tools, and only the adapter knows whether the answer is a
status code or a tool-error shape. ``agent/routes/errors.py`` maps them to HTTP.
"""

from __future__ import annotations


class NotFound(Exception):
    """The thing asked for does not exist — or exists where the caller cannot
    see it. The two are deliberately indistinguishable: telling a principal that
    another tenant's group exists is itself a disclosure."""

    def __init__(self, what: str, identifier: str) -> None:
        super().__init__(f"{what} {identifier!r} not found")
        self.what = what
        self.identifier = identifier


class Refused(Exception):
    """The caller holds the capability, but this particular use of it is refused —
    most often because it would escalate someone's access. Carries a reason an
    administrator can act on, since a bare "forbidden" here would be baffling."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class Conflict(Exception):
    """The change collides with what already exists — a duplicate name. ``code``
    is set where a client must branch on the kind of conflict rather than show it."""

    def __init__(self, reason: str, code: str | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.code = code


class Invalid(Exception):
    """The input is well-formed but means nothing the engine could apply — a
    restriction it would read as deny-all. Rejected rather than stored."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason
