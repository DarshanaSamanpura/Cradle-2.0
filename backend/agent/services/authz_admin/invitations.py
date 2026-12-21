"""Inviting people into the caller's tenant — how a tenant grows after its first
administrator (AUTHORIZATION.md §3 "Putting people in a tenant", CRADLE-DECISIONS.md #52).

An invitation names an email. When someone signed in with that email — and the
application has verified it (``tenancy.install_email_verifier``) — registers or
signs in, their principal joins the tenant with nothing granted: groups and seats
come after, through the usual endpoints. Verifying the email is the
application's job, never this one's (CRADLE-DECISIONS.md #53).

Only a principal in a tenant can invite: a tenant-less administrator — an
operator's own, in a single-tenant deployment — has no tenant to invite into.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg

from agent import paging
from agent.authz import Principal, requires
from agent.paging import Page, PageRequest
from agent.services.authz_admin._shared import parse_id, require_human, tenant_of
from agent.services.errors import Conflict, NotFound, Refused
from agent.transactions import connection, transactional

MAX_DAYS = 30


def _tenant(principal: Principal) -> uuid.UUID:
    require_human(principal)
    tenant = tenant_of(principal)
    if tenant is None:
        raise Refused("you are not in a tenant, so there is no tenant to invite into")
    return tenant


def _email(email: str) -> str:
    cleaned = email.strip().lower()
    if "@" not in cleaned or len(cleaned) > 320:
        raise Refused("an invitation needs an email address")
    return cleaned


def _row(row: Any) -> dict[str, Any]:
    return {"id": str(row["id"]), "email": row["email"],
            "expires_at": row["expires_at"].isoformat(),
            "accepted_at": None if row["accepted_at"] is None else row["accepted_at"].isoformat(),
            "revoked_at": None if row["revoked_at"] is None else row["revoked_at"].isoformat()}


@requires("authz_invitation:create", risk="write", entity_from_result="id",
          audit_fields=("email", "expires_at"))
@transactional
def create_invitation(principal: Principal, email: str, days: int = 7) -> dict[str, Any]:
    """Invite an email address into your tenant. The person joins once they sign in
    with it and the application has verified it, holding nothing until granted."""
    tenant = _tenant(principal)
    if not 1 <= days <= MAX_DAYS:
        raise Refused(f"an invitation lasts between 1 and {MAX_DAYS} days")
    expires = datetime.now(UTC) + timedelta(days=days)
    conn = connection()
    try:
        with conn.transaction(), conn.cursor() as cur:
            cur.execute(
                "INSERT INTO tenant_invitations (id, tenant_id, email, invited_by, expires_at) "
                "VALUES (gen_random_uuid(), %s, %s, %s, %s) "
                "RETURNING id, email, expires_at, accepted_at, revoked_at",
                (tenant, _email(email), uuid.UUID(principal.id), expires))
            row = cur.fetchone()
    except psycopg.errors.UniqueViolation:
        raise Conflict(f"{_email(email)} already has an open invitation") from None
    assert row is not None
    return _row(row)


# Newest first, with every column ascending as keyset paging needs.
_NEWEST_FIRST = (("-extract(epoch FROM created_at)", "numeric"), ("id", "uuid"))


@requires("authz_invitation:list", risk="read")
@transactional
def list_invitations(principal: Principal, page: PageRequest | None = None) -> Page:
    """Your tenant's invitations, newest first, a page at a time — open, used
    and revoked."""
    page = page or PageRequest()
    tenant = _tenant(principal)
    rest, rest_params = paging.tail(_NEWEST_FIRST, page)
    with connection().cursor() as cur:
        cur.execute("SELECT id, email, expires_at, accepted_at, revoked_at"  # nosec B608
                    + paging.sort_keys(_NEWEST_FIRST)
                    + " FROM tenant_invitations WHERE tenant_id = %s" + rest,
                    (tenant, *rest_params))
        return paging.page_of(cur.fetchall(), page, paging.row_key, _row)


@requires("authz_invitation:revoke", risk="write", entity="invitation_id")
@transactional
def revoke_invitation(principal: Principal, invitation_id: str) -> None:
    """Withdraw an invitation nobody has used yet."""
    tenant = _tenant(principal)
    iid = parse_id("invitation", invitation_id)
    with connection().cursor() as cur:
        cur.execute("UPDATE tenant_invitations SET revoked_at = now() WHERE id = %s "
                    "AND tenant_id = %s AND accepted_at IS NULL AND revoked_at IS NULL",
                    (iid, tenant))
        if cur.rowcount == 0:
            raise NotFound("open invitation", invitation_id)
