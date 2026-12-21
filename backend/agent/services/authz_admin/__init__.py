"""Administering the authorization framework — the template's own capabilities.

DERIVED FROM docs/reference/AUTHORIZATION.md ("The HTTP surface").

The framework governs its own administration rather than being a special case:
reading the catalogs is a capability like any other, granted through a group,
audited through the bus. Keys are prefixed ``authz_`` so they cannot collide
with a project's own domains — ``group`` or ``event`` are plausible business
resources.

Writes pass the escalation rule in ``_reach.py``: a group an administrator
changes must stay within what that administrator already has.

The first administrator is appointed by an operator with database access —
``make authz-grant`` — since nobody holds these capabilities in a fresh project.
"""

from __future__ import annotations

from agent.services.authz_admin.capability_detail import get_capability
from agent.services.authz_admin.event_detail import get_event
from agent.services.authz_admin.groups import (
    add_member,
    create_group,
    delete_group,
    grant_capability,
    remove_member,
    revoke_capability,
    update_group,
)
from agent.services.authz_admin.invitations import (
    create_invitation,
    list_invitations,
    revoke_invitation,
)
from agent.services.authz_admin.principals import get_principal_detail, list_principals
from agent.services.authz_admin.queries import (
    get_group,
    list_capabilities,
    list_events,
    list_groups,
)
from agent.services.authz_admin.restrictions import (
    RestrictionSpec,
    create_restriction,
    delete_restriction,
)
from agent.services.authz_admin.tool_catalog import list_tools

__all__ = [
    "RestrictionSpec",
    "add_member",
    "create_group",
    "create_invitation",
    "create_restriction",
    "delete_group",
    "delete_restriction",
    "get_capability",
    "get_event",
    "get_group",
    "get_principal_detail",
    "grant_capability",
    "list_capabilities",
    "list_events",
    "list_groups",
    "list_invitations",
    "list_principals",
    "list_tools",
    "remove_member",
    "revoke_invitation",
    "revoke_capability",
    "update_group",
]
