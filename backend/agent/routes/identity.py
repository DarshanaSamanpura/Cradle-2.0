"""``get_principal`` — the one place an HTTP request becomes a ``Principal``.

DERIVED FROM docs/reference/AUTHORIZATION.md §2 ("Constructing an agent
principal") and §6.

The JWT says *who* is calling; everything the authorization framework needs
beyond that — kind, owner, tenant, permissions — comes from the database through
the per-process cache (``agent/authz/cache.py``), never from the token. A token
lives for ``JWT_TTL_HOURS``; a tenant change or a revoked group must not.

**Seats** (docs/reference/VIRTUAL-EMPLOYEES.md §2). The token may name the seat
the caller chose to act in, but holdership is read from the database on every
request, so a token can only ever *select* among seats currently held:

* holds no seat — acts as itself, on its own groups (today's behaviour);
* holds one — acts in it, whatever the token says;
* holds several — acts in the one the token names; with no valid choice the
  request is refused with 409 until a seat is chosen (``POST /api/me/seat``).
  The body carries ``"code": "seat_required"`` so a client can tell this 409
  from a domain conflict without matching the sentence.

Per-user mode only: single-fabric mode has no principals.
"""

from __future__ import annotations

from fastapi import Depends, Header, HTTPException, Request

from agent.authz import Principal
from agent.authz.cache import PermissionCache
from agent.routes.auth_routes import _require_user
from agent.routes.dependencies import get_settings
from agent.settings import Settings


def get_principal(
    request: Request,
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),  # noqa: B008 — FastAPI DI, not a real call
) -> Principal:
    """The authenticated caller, resolved, with its permissions attached.

    401 when the token is missing or invalid, and when it names a principal with
    no stored row — a token issued before the authorization framework existed.
    Principal rows are created at login, so signing in again resolves it.
    """
    claims = _require_user(settings, authorization)
    principals: PermissionCache = request.app.state.principals
    stored = principals.principal(claims.user_id)
    if stored is None:
        raise HTTPException(status_code=401, detail="unknown principal — sign in again")
    caller = stored.in_seat(choose_seat(principals.holdings(stored.id), claims.seat_id))
    return caller.with_permissions(principals.resolve(caller))


class SeatRequired(HTTPException):
    """409: the caller holds several seats and the token names none of them."""

    code = "seat_required"

    def __init__(self) -> None:
        super().__init__(status_code=409, detail="you hold several seats — choose one to act in")


def choose_seat(held: frozenset[str], chosen: str | None) -> str | None:
    """The seat a request acts in, given the seats held now and the token's choice."""
    if chosen is not None and chosen in held:
        return chosen
    if len(held) <= 1:
        return next(iter(held), None)
    raise SeatRequired()
