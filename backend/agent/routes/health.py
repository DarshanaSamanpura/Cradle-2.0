"""GET /api/health — liveness and identity; GET /api/health/ready — readiness.

DERIVED FROM AGENT.md §8 (Interfaces).

``/api/health`` answers as long as the process runs. ``/api/health/ready`` also
asks the app database for one row in per-user mode, and answers 503 when it
cannot — so an orchestrator sends traffic only to a backend that can serve it.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from agent import __version__
from agent.routes.dependencies import get_settings
from agent.settings import Settings

log = logging.getLogger(__name__)

router = APIRouter()


@router.get("/api/health")
def health(settings: Settings = Depends(get_settings)) -> dict[str, Any]:  # noqa: B008 — FastAPI DI, not a real call
    return {
        "status": "ok",
        "agent": settings.agent_name,
        "hostname": settings.agent_hostname,
        "version": __version__,
        "languages": list(settings.languages),
        "fabric_strategy": settings.fabric_strategy,
    }


@router.get("/api/health/ready", response_model=None)
def ready(request: Request,
          settings: Settings = Depends(get_settings)) -> dict[str, Any] | JSONResponse:  # noqa: B008
    if not settings.is_per_user:
        return {"status": "ready", "database": "none"}
    pool = getattr(request.app.state, "db_pool", None)
    try:
        if pool is None:
            raise RuntimeError("no database pool")
        with pool.connection(timeout=2) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1")
    except Exception:  # noqa: BLE001 — any failure means not ready
        log.exception("readiness: the app database did not answer")
        return JSONResponse(status_code=503,
                            content={"status": "not ready", "database": "unreachable"})
    return {"status": "ready", "database": "ok"}
