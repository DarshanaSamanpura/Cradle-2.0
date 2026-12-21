"""Choosing the seat you act in — /api/me/seats and /api/me/seat.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §2 ("Acting in one seat at a
time").

Per-user mode only. Neither handler goes through ``get_principal``: a caller
holding several seats is refused there until they choose one, and these are how
they choose. Both read holdership through the same cache as every request, so
what they offer is exactly what ``get_principal`` will accept.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel

from agent import auth
from agent.authz.cache import PermissionCache
from agent.authz.schema import load_seat_titles
from agent.db import DbConn
from agent.routes.auth_routes import _require_user
from agent.routes.dependencies import get_db_conn, get_settings
from agent.settings import Settings

router = APIRouter()


class SeatChoice(BaseModel):
    seat_id: str


def _held(request: Request, holder_id: str) -> frozenset[str]:
    principals: PermissionCache = request.app.state.principals
    return principals.holdings(holder_id)


@router.get("/api/me/seats")
def my_seats(
    request: Request,
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),  # noqa: B008 — FastAPI DI
    conn: DbConn = Depends(get_db_conn),  # noqa: B008 — FastAPI DI
) -> dict[str, Any]:
    """The seats the caller holds, and which one the token has chosen."""
    claims = _require_user(settings, authorization)
    held = _held(request, claims.user_id)
    chosen = claims.seat_id if claims.seat_id in held else None
    return {"seats": load_seat_titles(conn, held), "chosen": chosen}


@router.post("/api/me/seat")
def choose_seat(
    body: SeatChoice,
    request: Request,
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),  # noqa: B008 — FastAPI DI
) -> dict[str, Any]:
    """Act in ``seat_id`` from now on: a new token naming it. 403 for a seat not held."""
    claims = _require_user(settings, authorization)
    try:
        seat = str(uuid.UUID(body.seat_id))
    except ValueError:
        raise HTTPException(status_code=403, detail="you do not hold that seat") from None
    if seat not in _held(request, claims.user_id):
        raise HTTPException(status_code=403, detail="you do not hold that seat")
    token = auth.create_token(claims.user_id, claims.email, secret=settings.jwt_secret,
                              ttl_hours=settings.jwt_ttl_hours, seat_id=seat)
    return {"seat_id": seat, "token": token}
