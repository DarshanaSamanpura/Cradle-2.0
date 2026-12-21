"""Domain exceptions to HTTP status — the adapter's half of "services never raise
``HTTPException``".

``NotPermitted`` is 403, kept distinct from 401: 401 means "we do not know who
you are", 403 means "we do, and the answer is no". ``NotFound`` is 404, and also
what a principal gets for something that exists outside its tenant.
``Refused`` is also 403 — the capability is held, but this use of it would
escalate someone — and carries the reason, since a bare "forbidden" would leave
an administrator guessing. ``Conflict`` is 409 and ``Invalid`` 422.
``SeatRequired`` is a 409 with a ``code``, so a client can offer the seat
chooser instead of showing a conflict.
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from agent.authz import BeyondLimits, BudgetExhausted, ConfirmationRequired, NotPermitted
from agent.routes.identity import SeatRequired
from agent.services.errors import Conflict, Invalid, NotFound, Refused


async def _not_permitted(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, NotPermitted)
    return JSONResponse(status_code=403,
                        content={"detail": "not permitted", "capability": exc.capability})


async def _beyond_limits(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, BeyondLimits)
    return JSONResponse(status_code=403, content={
        "detail": str(exc), "capability": exc.capability, "limit": exc.condition.description})


async def _confirmation_required(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ConfirmationRequired)
    return JSONResponse(status_code=403, content={
        "detail": str(exc), "capability": exc.capability, "risk": exc.risk})


async def _budget_exhausted(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, BudgetExhausted)
    return JSONResponse(status_code=403, content={
        "detail": str(exc), "capability": exc.capability, "budget": exc.budget.metric})


async def _not_found(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, NotFound)
    return JSONResponse(status_code=404, content={"detail": str(exc)})


async def _refused(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, Refused)
    return JSONResponse(status_code=403, content={"detail": exc.reason})


async def _conflict(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, Conflict)
    content = {"detail": exc.reason} if exc.code is None else {"detail": exc.reason, "code": exc.code}
    return JSONResponse(status_code=409, content=content)


async def _invalid(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, Invalid)
    return JSONResponse(status_code=422, content={"detail": exc.reason})


async def _seat_required(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, SeatRequired)
    return JSONResponse(status_code=409, content={"detail": exc.detail, "code": exc.code})


def install(app: FastAPI) -> None:
    app.add_exception_handler(NotPermitted, _not_permitted)
    app.add_exception_handler(BeyondLimits, _beyond_limits)
    app.add_exception_handler(ConfirmationRequired, _confirmation_required)
    app.add_exception_handler(BudgetExhausted, _budget_exhausted)
    app.add_exception_handler(NotFound, _not_found)
    app.add_exception_handler(Refused, _refused)
    app.add_exception_handler(Conflict, _conflict)
    app.add_exception_handler(Invalid, _invalid)
    app.add_exception_handler(SeatRequired, _seat_required)
