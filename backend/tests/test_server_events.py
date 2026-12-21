"""The lifespan owns the event bus: started with the app, audited, closed after —
and, end to end, events reaching each subscriber as their permissions allow."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from agent import transactions
from agent.authz import Permissions, Principal, requires
from agent.authz import capabilities as capabilities_mod
from agent.authz import schema as authz_schema
from agent.authz.cache import PermissionCache
from agent.events import InMemoryEventBus, emission
from agent.server import create_app
from agent.settings import Settings
from tests.authz.test_decisions import _capability, _group, _join, _restrict
from tests.conftest import fake_seed
from tests.events.conftest import Recorder, owned, wait_until
from tests.fixtures.services import employee


def _audit_rows(url: str) -> list[dict]:
    with psycopg.connect(url, row_factory=dict_row) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT event_key, actor_id, entity_id, source, correlation_id, result_count "
            "FROM audit_log ORDER BY occurred_at"
        )
        return cur.fetchall()


def _can(*keys: str) -> Principal:
    return Principal(id="alice", kind="human").with_permissions(
        Permissions(capabilities=frozenset(keys))
    )


def test_single_fabric_runs_an_in_memory_bus_with_no_audit(single_settings: Settings) -> None:
    """No database and no Redis — `make dev` still needs nothing but Python."""
    with TestClient(create_app(single_settings)) as client:
        bus = client.app.state.event_bus  # type: ignore[attr-defined]
        assert isinstance(bus, InMemoryEventBus)
        assert emission.installed() is bus
        assert bus._subscriptions == {}
    assert emission.installed() is None


def test_a_capability_call_is_audited_end_to_end(
    per_user_settings: Settings, postgres_url: str
) -> None:
    alice = _can("example_employee:update", "example_employee:read")
    with TestClient(create_app(per_user_settings, seed_fn=fake_seed)):
        employee.update_employee(alice, "e1", department="finance")
        with pytest.raises(Exception, match="may not invoke"):
            employee.archive_employee(alice, "e1")
        employee.list_employees(alice)

        assert wait_until(lambda: len(_audit_rows(postgres_url)) == 3)

    rows = _audit_rows(postgres_url)
    assert [(r["event_key"], r["entity_id"], r["result_count"]) for r in rows] == [
        ("example_employee.update.succeeded", "e1", None),
        ("example_employee.archive.failed", "e1", None),
        ("example_employee.read.succeeded", None, 3),
    ]
    assert rows[0]["source"].endswith("commands.update_employee")
    assert all(r["correlation_id"] for r in rows)


def test_the_lifespan_installs_and_removes_the_transaction_pool(
    per_user_settings: Settings,
) -> None:
    with TestClient(create_app(per_user_settings, seed_fn=fake_seed)):
        assert transactions._pool is not None
    assert transactions._pool is None


def test_audit_can_be_turned_off(per_user_settings: Settings) -> None:
    settings = per_user_settings.model_copy(update={"audit_sink": "none"})
    with TestClient(create_app(settings, seed_fn=fake_seed)) as client:
        subscribed = set(client.app.state.event_bus._subscriptions)  # type: ignore[attr-defined]
        assert "audit" not in subscribed and subscribed <= {"seat-runtime"}


def test_a_bus_that_cannot_start_refuses_startup_and_releases_the_pool(
    per_user_settings: Settings,
) -> None:
    settings = per_user_settings.model_copy(
        update={"event_bus": "redis", "redis_url": "redis://127.0.0.1:1/0"}
    )
    with pytest.raises(Exception, match="(?i)connect"):
        with TestClient(create_app(settings, seed_fn=fake_seed)):
            pass
    assert emission.installed() is None


TRUMP = {"id": "e-45", "name": "Donald", "department": "finance", "salary": 400_000}
UPDATED = "example_staff.update.succeeded"


@pytest.fixture
def staff_update() -> Iterator[Callable[[Principal], dict]]:
    """A capability returning a full record, salary included — declared here and
    removed afterwards, so it never leaks into other tests' registry."""
    saved = dict(capabilities_mod._DECLARATIONS)

    @requires("example_staff:update", risk="write", entity_from_result="id")
    def update(principal: Principal) -> dict:
        return dict(TRUMP)

    yield update
    capabilities_mod._DECLARATIONS.clear()
    capabilities_mod._DECLARATIONS.update(saved)


def _person(conn: psycopg.Connection, group: uuid.UUID) -> Principal:
    pid = str(uuid.uuid4())
    authz_schema.ensure_principal(conn, pid)
    _join(conn, pid, group)
    return Principal(id=pid, kind="human")


def test_subscribers_see_one_event_as_their_real_permissions_allow(
    per_user_settings: Settings, db_conn: psycopg.Connection,
    staff_update: Callable[[Principal], dict],
) -> None:
    """Major Task 5b's "done when", against real groups and restrictions in
    PostgreSQL: HR sees everything, Alice loses salary, Bob's row filter skips
    Trump for Bob alone — and removing Alice from her group stops delivery on
    the next event, with nothing re-subscribed."""
    caller = Principal(id="caller", kind="human").with_permissions(
        Permissions(capabilities=frozenset({"example_staff:update"}))
    )

    with TestClient(create_app(per_user_settings, seed_fn=fake_seed)) as client:
        # Granted after startup: the registry sync at startup retires any
        # capability absent from registry.json, which a test-only one is.
        capability = _capability(db_conn, "example_staff:update")
        hr_group = _group(db_conn, "hr", [capability])
        viewers = _group(db_conn, "viewers", [capability])
        engineering = _group(db_conn, "engineering-leads", [capability])
        _restrict(db_conn, "group", viewers, "example_staff", denied=["salary"])
        _restrict(db_conn, "group", engineering, "example_staff",
                  predicate={"field": "department", "op": "eq", "value": "engineering"})
        people = {"hr": _person(db_conn, hr_group), "alice": _person(db_conn, viewers),
                  "bob": _person(db_conn, engineering)}
        views = {name: Recorder() for name in people}
        bus = client.app.state.event_bus  # type: ignore[attr-defined]
        for name, principal in people.items():
            bus.subscribe(owned(name, principal, views[name], UPDATED))

        staff_update(caller)
        assert wait_until(lambda: len(views["hr"].events) == 1
                          and len(views["alice"].events) == 1)

        with db_conn.cursor() as cur:
            cur.execute("DELETE FROM principal_groups WHERE principal_id = %s",
                        (uuid.UUID(people["alice"].id),))
        db_conn.commit()
        # Revocation takes effect within a notification's latency of the commit,
        # not at the commit itself — the documented window. Wait it out, so the
        # next event is judged on the new permissions rather than racing them.
        cache = client.app.state.principals  # type: ignore[attr-defined]
        assert wait_until(lambda: not cache.resolve(people["alice"]).allows("example_staff:update"))
        staff_update(caller)
        assert wait_until(lambda: len(views["hr"].events) == 2)

    assert views["hr"].bodies == [TRUMP, TRUMP]
    assert views["alice"].bodies == [{k: v for k, v in TRUMP.items() if k != "salary"}]
    assert views["bob"].events == []
    assert views["hr"].events[0].header.entity.id == "e-45"


# ── The permission cache in the lifespan (Major Task 5c) ────────────


def test_repeat_deliveries_are_served_from_memory(
    per_user_settings: Settings, db_conn: psycopg.Connection,
    staff_update: Callable[[Principal], dict],
) -> None:
    caller = Principal(id="caller", kind="human").with_permissions(
        Permissions(capabilities=frozenset({"example_staff:update"}))
    )
    with TestClient(create_app(per_user_settings, seed_fn=fake_seed)) as client:
        cache = client.app.state.principals  # type: ignore[attr-defined]
        assert isinstance(cache, PermissionCache) and cache.enabled
        resolve = cache.resolve

        group = _group(db_conn, "hr", [_capability(db_conn, "example_staff:update")])
        hr = _person(db_conn, group)
        # Let the setup's own invalidations arrive, then warm the entry.
        assert wait_until(lambda: resolve(hr) is not None and cache.hits >= 1)
        misses_before = cache.misses

        seen = Recorder()
        client.app.state.event_bus.subscribe(  # type: ignore[attr-defined]
            owned("hr", hr, seen, UPDATED)
        )
        for _ in range(5):
            staff_update(caller)
        assert wait_until(lambda: len(seen.events) == 5)

    # The subscribe-time check and all five deliveries: not one database lookup.
    assert cache.misses == misses_before


def test_a_cache_size_of_zero_resolves_from_the_database(
    per_user_settings: Settings, db_conn: psycopg.Connection,
) -> None:
    settings = per_user_settings.model_copy(update={"authz_cache_size": 0})
    with TestClient(create_app(settings, seed_fn=fake_seed)) as client:
        cache = client.app.state.principals  # type: ignore[attr-defined]
        someone = _person(db_conn, _group(db_conn, "g", []))
        cache.resolve(someone)
        cache.resolve(someone)
        assert not cache.enabled and cache.misses == 2 and len(cache) == 0


def test_single_fabric_has_no_resolver(single_settings: Settings) -> None:
    with TestClient(create_app(single_settings)) as client:
        assert client.app.state.principals is None  # type: ignore[attr-defined]


def test_shutdown_disables_the_cache(per_user_settings: Settings) -> None:
    with TestClient(create_app(per_user_settings, seed_fn=fake_seed)) as client:
        cache = client.app.state.principals  # type: ignore[attr-defined]
    assert not cache.enabled
