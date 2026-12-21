"""Fixture read capabilities."""

from __future__ import annotations

from typing import Any

from agent.authz import Principal, requires


@requires("example_employee:read", risk="read")
def list_employees(
    principal: Principal, *, department: str | None = None
) -> list[dict[str, Any]]:
    """A plain read. Keyword-only filter, so the principal stays unambiguously first."""
    rows = [
        {"id": "e1", "name": "Ada", "department": "engineering", "salary": 120_000},
        {"id": "e2", "name": "Grace", "department": "engineering", "salary": 135_000},
        {"id": "e3", "name": "Katherine", "department": "finance", "salary": 110_000},
    ]
    if department is not None:
        rows = [r for r in rows if r["department"] == department]
    return rows


@requires("example_employee:get", risk="read", entity="employee_id")
async def get_employee(principal: Principal, employee_id: str) -> dict[str, Any] | None:
    """An async capability — the decorator has to wrap both kinds identically."""
    for row in list_employees(principal):
        if row["id"] == employee_id:
            return row
    return None
