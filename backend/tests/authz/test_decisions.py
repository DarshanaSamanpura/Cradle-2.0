"""Tests for agent/authz/decisions.py — resolution against a real database."""

from __future__ import annotations

import json
import uuid

import pytest

from agent.authz import schema
from agent.authz.decisions import NotPermitted, authorize, resolve
from agent.authz.permissions import Permissions
from agent.authz.principal import Principal
from agent.db import DbConn


def _principal(conn: DbConn, kind: str = "human", owner_id: str | None = None) -> str:
    pid = str(uuid.uuid4())
    schema.ensure_principal(conn, pid, kind=kind, owner_id=owner_id)
    return pid


def _capability(conn: DbConn, key: str, *, retired: bool = False) -> uuid.UUID:
    cid = uuid.uuid4()
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO system_functions (id, key, module, function, retired_at) "
            "VALUES (%s, %s, 'm', 'f', %s)",
            (cid, key, "2020-01-01" if retired else None),
        )
    conn.commit()
    return cid


def _group(conn: DbConn, name: str, capability_ids: list[uuid.UUID]) -> uuid.UUID:
    gid = uuid.uuid4()
    with conn.cursor() as cur:
        cur.execute("INSERT INTO groups (id, name) VALUES (%s, %s)", (gid, name))
        for cap_id in capability_ids:
            cur.execute(
                "INSERT INTO group_functions (group_id, function_id) VALUES (%s, %s)",
                (gid, cap_id),
            )
    conn.commit()
    return gid


def _join(conn: DbConn, principal_id: str, group_id: uuid.UUID) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO principal_groups (principal_id, group_id) VALUES (%s, %s)",
            (uuid.UUID(principal_id), group_id),
        )
    conn.commit()


def _restrict(
    conn: DbConn, scope: str, target: uuid.UUID | str, resource: str,
    *, denied: list[str] | None = None, predicate: dict | str | None = None,
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO data_restrictions (id, scope, target_id, resource, "
            "denied_columns, row_predicate) VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb)",
            (uuid.uuid4(), scope, target if isinstance(target, uuid.UUID) else uuid.UUID(target),
             resource, json.dumps(denied or []),
             json.dumps(predicate) if predicate is not None else None),
        )
    conn.commit()


def _human(pid: str) -> Principal:
    return Principal(id=pid, kind="human")


# ── Capabilities ────────────────────────────────────────────────────


def test_a_principal_in_no_groups_has_nothing(db_conn: DbConn) -> None:
    pid = _principal(db_conn)
    assert resolve(db_conn, _human(pid)).capabilities == frozenset()


def test_group_membership_grants_capabilities(db_conn: DbConn) -> None:
    pid = _principal(db_conn)
    cap = _capability(db_conn, "example_employee:read")
    _join(db_conn, pid, _group(db_conn, "analysts", [cap]))
    assert resolve(db_conn, _human(pid)).capabilities == frozenset({"example_employee:read"})


def test_capabilities_union_across_groups(db_conn: DbConn) -> None:
    """A principal may belong to many groups and holds the union of them."""
    pid = _principal(db_conn)
    read = _capability(db_conn, "example_employee:read")
    update = _capability(db_conn, "example_employee:update")
    _join(db_conn, pid, _group(db_conn, "analysts", [read]))
    _join(db_conn, pid, _group(db_conn, "hr", [update]))
    assert resolve(db_conn, _human(pid)).capabilities == {"example_employee:read", "example_employee:update"}


def test_retired_capabilities_are_not_granted(db_conn: DbConn) -> None:
    """Retire-not-delete keeps the grant row, so the exclusion has to happen
    here — otherwise retiring a capability would have no effect at all."""
    pid = _principal(db_conn)
    cap = _capability(db_conn, "example_employee:read", retired=True)
    _join(db_conn, pid, _group(db_conn, "analysts", [cap]))
    assert resolve(db_conn, _human(pid)).capabilities == frozenset()


# ── The Buddy rule ──────────────────────────────────────────────────


def test_a_buddy_resolves_to_its_owners_permissions(db_conn: DbConn) -> None:
    owner = _principal(db_conn)
    buddy = _principal(db_conn, kind="agent", owner_id=owner)
    cap = _capability(db_conn, "example_employee:read")
    _join(db_conn, owner, _group(db_conn, "analysts", [cap]))

    resolved = resolve(db_conn, Principal(id=buddy, kind="agent", owner_id=owner))
    assert resolved.capabilities == frozenset({"example_employee:read"})


def test_a_buddy_cannot_exceed_its_owner(db_conn: DbConn) -> None:
    """Even given its own group membership. Resolution starts from acts_for, so
    the agent's own grants are never consulted — which is the invariant the
    whole Buddy model rests on."""
    owner = _principal(db_conn)
    buddy = _principal(db_conn, kind="agent", owner_id=owner)
    privileged = _capability(db_conn, "example_employee:archive")
    _join(db_conn, buddy, _group(db_conn, "admins", [privileged]))

    resolved = resolve(db_conn, Principal(id=buddy, kind="agent", owner_id=owner))
    assert resolved.capabilities == frozenset()


# ── Column restrictions ─────────────────────────────────────────────


def test_a_group_restriction_denies_the_column(db_conn: DbConn) -> None:
    pid = _principal(db_conn)
    cap = _capability(db_conn, "example_employee:read")
    gid = _group(db_conn, "analysts", [cap])
    _join(db_conn, pid, gid)
    _restrict(db_conn, "group", gid, "example_employee", denied=["salary"])

    assert resolve(db_conn, _human(pid)).denied_for("example_employee") == frozenset({"salary"})


def test_several_restrictions_on_one_group_and_resource_all_apply(db_conn: DbConn) -> None:
    """They used to overwrite one another, the survivor being whichever row the
    database happened to return last — an order SQL does not guarantee."""
    pid = _principal(db_conn)
    gid = _group(db_conn, "analysts", [_capability(db_conn, "example_employee:read")])
    _join(db_conn, pid, gid)
    _restrict(db_conn, "group", gid, "example_employee", denied=["salary"],
              predicate={"field": "department", "op": "eq", "value": "finance"})
    _restrict(db_conn, "group", gid, "example_employee", denied=["bonus"],
              predicate={"field": "level", "op": "lt", "value": 5})

    permissions = resolve(db_conn, _human(pid))
    assert permissions.denied_for("example_employee") == frozenset({"salary", "bonus"})
    row_filter = permissions.filter_for("example_employee")
    assert row_filter is not None and len(row_filter.alternatives) == 1
    assert {p.field for p in row_filter.alternatives[0]} == {"department", "level"}


def test_a_second_granting_group_without_the_restriction_loosens_it(db_conn: DbConn) -> None:
    """Least restrictive across the groups that grant the resource: if one of
    them does not deny salary, the principal sees salary. Adding a group never
    takes access away."""
    pid = _principal(db_conn)
    cap = _capability(db_conn, "example_employee:read")
    restricted = _group(db_conn, "analysts", [cap])
    open_group = _group(db_conn, "hr", [cap])
    _join(db_conn, pid, restricted)
    _join(db_conn, pid, open_group)
    _restrict(db_conn, "group", restricted, "example_employee", denied=["salary"])

    assert resolve(db_conn, _human(pid)).denied_for("example_employee") == frozenset()


def test_an_unrelated_group_does_not_loosen_a_restriction(db_conn: DbConn) -> None:
    """The refinement that makes restrictions usable. A group granting some
    other resource has no opinion about this one — otherwise a restricted-viewer
    group would stop restricting the moment its members joined anything else."""
    pid = _principal(db_conn)
    employee_read = _capability(db_conn, "example_employee:read")
    invoice_read = _capability(db_conn, "example_invoice:read")
    restricted = _group(db_conn, "analysts", [employee_read])
    unrelated = _group(db_conn, "billing", [invoice_read])
    _join(db_conn, pid, restricted)
    _join(db_conn, pid, unrelated)
    _restrict(db_conn, "group", restricted, "example_employee", denied=["salary"])

    assert resolve(db_conn, _human(pid)).denied_for("example_employee") == frozenset({"salary"})


def test_principal_scope_tightens_on_top_of_groups(db_conn: DbConn) -> None:
    pid = _principal(db_conn)
    cap = _capability(db_conn, "example_employee:read")
    gid = _group(db_conn, "analysts", [cap])
    _join(db_conn, pid, gid)
    _restrict(db_conn, "group", gid, "example_employee", denied=["salary"])
    _restrict(db_conn, "principal", pid, "example_employee", denied=["ssn"])

    assert resolve(db_conn, _human(pid)).denied_for("example_employee") == {"salary", "ssn"}


# ── Row restrictions ────────────────────────────────────────────────


def test_a_group_row_predicate_becomes_a_filter(db_conn: DbConn) -> None:
    pid = _principal(db_conn)
    cap = _capability(db_conn, "example_employee:read")
    gid = _group(db_conn, "analysts", [cap])
    _join(db_conn, pid, gid)
    _restrict(db_conn, "group", gid, "example_employee",
              predicate={"field": "department", "op": "eq", "value": "finance"})

    row_filter = resolve(db_conn, _human(pid)).filter_for("example_employee")
    assert row_filter is not None
    assert row_filter.alternatives[0][0].field == "department"


def test_an_unreadable_predicate_denies_every_row(db_conn: DbConn) -> None:
    """Fail closed. A restriction nobody can parse must show no rows rather than
    all of them — the opposite reading silently grants what the author withheld.

    The database CHECK rejects most malformed shapes on write; this is the one
    that gets past it, an unknown operator.
    """
    pid = _principal(db_conn)
    cap = _capability(db_conn, "example_employee:read")
    gid = _group(db_conn, "analysts", [cap])
    _join(db_conn, pid, gid)
    _restrict(db_conn, "group", gid, "example_employee",
              predicate={"field": "department", "op": "regex", "value": ".*"})

    row_filter = resolve(db_conn, _human(pid)).filter_for("example_employee")
    assert row_filter is not None
    assert row_filter.alternatives[0][0].field == "deny_all_sentinel"


# ── authorize ───────────────────────────────────────────────────────


def test_authorize_allows_a_held_capability() -> None:
    principal = Principal(id="u1", kind="human").with_permissions(
        Permissions(capabilities=frozenset({"example_employee:read"}))
    )
    authorize(principal, "example_employee:read")


def test_authorize_denies_one_not_held() -> None:
    principal = Principal(id="u1", kind="human").with_permissions(Permissions())
    with pytest.raises(NotPermitted, match="example_employee:read"):
        authorize(principal, "example_employee:read")


def test_authorize_denies_an_unresolved_principal() -> None:
    with pytest.raises(NotPermitted):
        authorize(Principal(id="u1", kind="human"), "example_employee:read")
