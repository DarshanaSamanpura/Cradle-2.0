"""Authorization — what a principal is permitted to do.

DERIVED FROM docs/reference/AUTHORIZATION.md. Authentication lives elsewhere
(`agent/auth.py` for JWT and bcrypt — hence `authz` here, so the
authentication/authorization distinction is visible in the import itself); this package is only about permissions
once identity is already established.

The public surface:

    from agent.authz import Principal, requires

    @requires("employee:read", risk="read")
    def list_employees(principal: Principal, *, department: str | None = None): ...

Enforcement happens in the service layer, once, so that HTTP routes and agent
tools — both thin adapters over the same functions — inherit it without either
path being able to drift from the other.
"""

from __future__ import annotations

from agent.authz.capabilities import (
    CapabilitySpec,
    RiskClass,
    capability_of,
    declarations,
    requires,
)
from agent.authz.decisions import NotPermitted, authorize, resolve
from agent.authz.limits import (
    BeyondLimits,
    BudgetExhausted,
    ConfirmationRequired,
    SentToOwner,
)
from agent.authz.permissions import Permissions, Predicate, RowFilter
from agent.authz.principal import Principal, PrincipalKind

__all__ = [
    "BeyondLimits",
    "BudgetExhausted",
    "CapabilitySpec",
    "ConfirmationRequired",
    "SentToOwner",
    "NotPermitted",
    "Permissions",
    "Predicate",
    "RowFilter",
    "authorize",
    "resolve",
    "Principal",
    "PrincipalKind",
    "RiskClass",
    "capability_of",
    "declarations",
    "requires",
]
