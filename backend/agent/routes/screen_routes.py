"""The Assistant panel's own endpoints — /api/screen/*.

DERIVED FROM CRADLE-DECISIONS.md #100. Per-user mode only. Messages to the Screen
Assistant go through ``POST /api/agui/screen`` (#112); what is here acts on
what it filled.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from agent.authz import Principal
from agent.routes.identity import get_principal
from agent.screens.undo import undo_fill as undo

router = APIRouter()


@router.post("/api/screen/fills/{fill_id}/undo")
def undo_fill(
    fill_id: str,
    principal: Principal = Depends(get_principal),  # noqa: B008
) -> dict[str, Any]:
    return undo(principal, fill_id)
