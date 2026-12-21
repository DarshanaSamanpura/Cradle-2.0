"""Fixture write capabilities, one per risk class that matters."""

from __future__ import annotations

from typing import Any

from agent.authz import Principal, requires


@requires("example_employee:update", risk="write", entity="employee_id")
def update_employee(
    principal: Principal, employee_id: str, *, department: str
) -> dict[str, Any]:
    return {"id": employee_id, "department": department}


@requires("example_employee:archive", risk="irreversible", entity="employee_id")
def archive_employee(principal: Principal, employee_id: str) -> None:
    """Irreversible, so denied to agent principals unless deliberately granted."""


@requires("example_employee:sync_directory")
def sync_employee_directory(principal: Principal) -> int:
    """Deliberately unclassified.

    An omitted risk class means *most restrictive*, not *unrestricted* — so this
    is closed to agents until someone classifies it. The failure mode is an agent
    that cannot do something, which surfaces in testing, rather than an agent that
    can do everything, which surfaces in production.
    """
    return 0
