"""Putting a principal in a tenant — the only way a tenant is ever set.

DERIVED FROM docs/reference/AUTHORIZATION.md §3 ("Putting people in a tenant")
and CRADLE-DECISIONS.md #52, #53.

Every query in the framework matches tenants by equality, so isolation holds
once a principal has the right tenant. This module is how it gets one: an
operator places a tenant's first administrator (``authz-grant --tenant``), and
that administrator invites the rest by email. An invited person joins when they
register or sign in — **once the application says their email is verified**.

**Verifying an email is the application's job.** Cradle does not send mail and
does not know how a project proves an address belongs to someone — a link, a
code, single sign-on, an administrator who knows them. It asks one question
through a verifier the project installs at import::

    from agent.authz import tenancy
    tenancy.install_email_verifier(my_verifier)  # (user_id, email) -> bool

Without one, nobody joins by invitation: an unverified address would let whoever
registered it first into the inviting tenant. ``make audit`` Task 11 fails a
project whose AGENT.md §10 says ``Tenancy: multi`` and that installs none.

A tenant is set **once**. ``place`` fills an empty tenant only, and only for a
principal that holds nothing yet — no group, no seat, no agent — because those
belong to the tenant they were made in, and moving the principal would strand
them on the wrong side of the boundary. Moving someone between tenants is not
supported: they register again.

Not capabilities: they run for the principal itself, at registration and login,
like ``ensure_principal``. Issuing invitations is a capability —
``services/authz_admin/invitations.py``.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable

from agent.db import DbConn

log = logging.getLogger(__name__)

#: ``(user_id, email) -> True`` when the application has verified that the person
#: signed in as ``user_id`` controls ``email``.
EmailVerifier = Callable[[str, str], bool]

_verifier: EmailVerifier | None = None


class TenancyError(Exception):
    """A placement that cannot be made; the message says why."""


def install_email_verifier(verifier: EmailVerifier | None) -> None:
    """Install the project's email verifier — ``None`` stops anyone joining by invitation."""
    global _verifier
    _verifier = verifier


def email_verifier_installed() -> bool:
    return _verifier is not None


def email_verified(user_id: str, email: str) -> bool:
    """The verifier's answer. No verifier, an exception, or anything but ``True`` is no."""
    if _verifier is None:
        return False
    try:
        return _verifier(user_id, email) is True
    except Exception:  # noqa: BLE001 — a failing verifier verifies nothing
        log.exception("email verifier failed for user %s — treating the email as unverified",
                      user_id)
        return False


def ensure_tenant(conn: DbConn, name: str) -> tuple[uuid.UUID, bool]:
    """The tenant called ``name``, created if missing. Does not commit."""
    cleaned = name.strip()
    if not cleaned:
        raise TenancyError("a tenant needs a name")
    with conn.cursor() as cur:
        cur.execute("INSERT INTO tenants (id, name) VALUES (%s, %s) "
                    "ON CONFLICT (name) DO NOTHING RETURNING id", (uuid.uuid4(), cleaned))
        row = cur.fetchone()
        if row is not None:
            return row["id"], True
        cur.execute("SELECT id FROM tenants WHERE name = %s", (cleaned,))
        found = cur.fetchone()
    assert found is not None  # the conflict proved it exists
    return found["id"], False


def place(conn: DbConn, principal_id: str, tenant_id: uuid.UUID) -> bool:
    """Put a principal that has no tenant into ``tenant_id``. Does not commit.

    True if it moved, False if it was already there. Raises ``TenancyError`` for
    a principal in another tenant, or one that already holds something."""
    pid = uuid.UUID(principal_id)
    with conn.cursor() as cur:
        cur.execute("SELECT tenant_id FROM principals WHERE id = %s FOR UPDATE", (pid,))
        row = cur.fetchone()
        if row is None:
            raise TenancyError("no such principal")
        if row["tenant_id"] == tenant_id:
            return False
        if row["tenant_id"] is not None:
            raise TenancyError("already belongs to another tenant — a tenant is set once")
        cur.execute(
            "SELECT EXISTS (SELECT 1 FROM principal_groups WHERE principal_id = %(p)s) "
            "    OR EXISTS (SELECT 1 FROM position_holders WHERE holder_id = %(p)s) "
            "    OR EXISTS (SELECT 1 FROM positions WHERE implicit_for = %(p)s) "
            "    OR EXISTS (SELECT 1 FROM principals WHERE owner_id = %(p)s) AS holds",
            {"p": pid})
        holds = cur.fetchone()
        if holds is not None and holds["holds"]:
            raise TenancyError("already holds a group, a seat or an agent outside any tenant "
                               "— remove them first, then place")
        cur.execute("UPDATE principals SET tenant_id = %s WHERE id = %s", (tenant_id, pid))
    return True


def join_invited(conn: DbConn, user_id: str, email: str) -> uuid.UUID | None:
    """Put a tenant-less person into the tenant that invited ``email`` — if the
    application has verified the email. Commits when it places them.

    Returns the tenant joined, or None: no verified email, no open invitation, a
    tenant already set, or something already held. The oldest open invitation
    wins; any other stays open and unused, since a tenant is set once."""
    with conn.cursor() as cur:
        cur.execute("SELECT tenant_id FROM principals WHERE id = %s", (uuid.UUID(user_id),))
        row = cur.fetchone()
    if row is None or row["tenant_id"] is not None or not email_verified(user_id, email):
        return None
    with conn.cursor() as cur:
        cur.execute("SELECT id, tenant_id FROM tenant_invitations WHERE email = %s "
                    "AND accepted_at IS NULL AND revoked_at IS NULL AND expires_at > now() "
                    "ORDER BY created_at LIMIT 1 FOR UPDATE", (email.lower().strip(),))
        invitation = cur.fetchone()
        if invitation is None:
            conn.rollback()
            return None
        try:
            place(conn, user_id, invitation["tenant_id"])
        except TenancyError as err:
            conn.rollback()
            log.warning("invited user %s was not placed: %s", user_id, err)
            return None
        cur.execute("UPDATE tenant_invitations SET accepted_at = now(), accepted_by = %s "
                    "WHERE id = %s", (uuid.UUID(user_id), invitation["id"]))
    conn.commit()
    return invitation["tenant_id"]
