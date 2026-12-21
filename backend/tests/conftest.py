"""Shared pytest fixtures.

These fixtures decouple tests from a running HippoDb so unit tests stay fast
and deterministic. Integration tests (marked ``@pytest.mark.integration``)
can opt back into a real HippoDb when needed.

The app database is the exception: since Cradle v2.0.0 it is PostgreSQL, which
has no in-process mode, so tests that touch it run against a real throwaway
container (see ``postgres_url``). That is a deliberate trade -- a fake would
keep the suite Docker-free but stop it exercising real SQL, real constraints
and real UniqueViolations, which is most of what these tests are for.

Every test in this suite is guaranteed to never read the real
``backend/.env``, regardless of whether that file exists, unless it
explicitly requests the ``real_dotenv_settings`` fixture below — see the
module-level block immediately after the imports for why that guarantee
has to start before pytest even finishes collection.
"""

from __future__ import annotations

import os
import uuid

# ── Process-wide isolation — must run before `agent.server` is imported ────
#
# `agent/server.py` builds a module-level default app (`app = create_app()`)
# as an import-time side effect. The first test MODULE pytest collects that
# imports `agent.server` — this file included, plus e.g. test_server.py —
# triggers that side effect during COLLECTION, before any fixture (even an
# autouse one) has run. A fixture-only fix would arrive too late for that
# call, so the guards below are plain top-level statements instead, and this
# file is guaranteed to be imported before any test module (conftest.py
# always is).
#
# 1. `Settings.model_config["env_file"]` decides whether ANY `Settings()`
#    call — bare or not, here or deep inside application code — reads the
#    real `backend/.env`. A deployed project's `.env` can carry a real
#    `ANTHROPIC_API_KEY`, a non-default `AGENT_NAME`, etc. pydantic-settings
#    re-reads `cls.model_config` fresh on every `Settings()` call (see
#    `pydantic_settings.main.BaseSettings.settings_customise_sources`), so
#    mutating the shared dict once, here, covers every `Settings()`
#    constructed anywhere for the rest of the process — including the
#    import-time one below, and every bare `Settings()` in test_settings.py /
#    test_seed_load.py.
# 2. `LITELLM_MODE` — litellm's own `__init__.py` runs
#    `dotenv.load_dotenv()` against the nearest `.env` whenever this env var
#    is unset or "DEV" (see `docs/protocols/SDK-LINKAGE.md`). The reference
#    agent runtime (`agent/runtime/llm.py`) imports litellm, and the runtime
#    tests import it too; unguarded, that import would leak real secrets from
#    `.env` straight into `os.environ` for the rest of the test session — which bypasses guard (1) entirely, since
#    `os.environ` is itself a settings source independent of `env_file`. Set
#    defensively, before that import can ever happen.
# 3. `APP_DB_URL` — belt-and-braces for the same import-time `create_app()`
#    call. Pinned to empty: the app database is PostgreSQL, so a
#    pool opens only in a started per-user app, and every test that needs a
#    database gets the throwaway container's URL explicitly (see
#    `postgres_url`). An empty default means a stray per-user app fails at
#    startup naming the variable, instead of reaching a developer's real
#    database through an exported shell variable. (It was `sqlite://:memory:`
#    before the PostgreSQL move, which the pool now refuses outright.)
os.environ.setdefault("LITELLM_MODE", "test")
os.environ["APP_DB_URL"] = ""

from agent.settings import Settings, reset_settings_cache  # noqa: E402

_REAL_ENV_FILE = Settings.model_config.get("env_file")  # captured for the opt-in fixture below
Settings.model_config["env_file"] = None

from collections.abc import Iterator  # noqa: E402
from typing import Any  # noqa: E402

import psycopg  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

from agent import business_time, db, logging_config, migrate  # noqa: E402
from agent.authz import schema as authz_schema  # noqa: E402
from agent.events import Event, Subscription, emission  # noqa: E402
from agent.events import audit as audit_schema  # noqa: E402
from agent.server import create_app  # noqa: E402 — safe now env_file is neutralized above

# ── Settings isolation fixtures ─────────────────────────────────────

_PROVIDER_KEYS = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "XAI_API_KEY", "GOOGLE_API_KEY",
                  "GEMINI_API_KEY", "COHERE_API_KEY", "MISTRAL_API_KEY")


@pytest.fixture(autouse=True)
def _isolated_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep every test's ``Settings()`` off the real ``backend/.env``.

    The module-level statements above already neutralize
    ``Settings.model_config["env_file"]`` for collection-time imports (see
    the comment there — a fixture alone can't reach those). This fixture
    re-asserts the same thing per test via ``monkeypatch`` so a test that
    pokes ``Settings.model_config`` directly still gets cleaned up
    afterwards, and it clears the module-level settings cache before and
    after each test so one test's ``get_settings()`` singleton can never
    leak into the next. A test that genuinely needs real ``.env``-loading
    behavior should request ``real_dotenv_settings`` below instead of
    touching ``model_config`` itself.
    """
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    # The agent runtime exports provider keys into os.environ for LiteLLM
    # (agent/runtime/llm.py). Registering each with monkeypatch restores it — or
    # removes it — after every test, so one test's key never makes a later
    # test's Settings() look configured for an LLM.
    for key in _PROVIDER_KEYS:
        monkeypatch.setenv(key, os.environ.get(key, ""))
    # A deployment's own zone (a container given the .env) never reaches a test, and
    # a test that changes the organization's clock never leaves it changed (#74).
    for key in ("BUSINESS_TIMEZONE", "SCHEDULE_DEFAULT_TIMEZONE"):
        monkeypatch.delenv(key, raising=False)
    business_time.configure("UTC")
    reset_settings_cache()
    yield
    business_time.configure("UTC")
    reset_settings_cache()


@pytest.fixture
def real_dotenv_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Opt a single test back into reading the real ``backend/.env``.

    Request this fixture only in a test that is actually about ``.env``
    loading itself. ``monkeypatch`` reverts the override at teardown
    regardless of how the test exits, so isolation resumes for the next
    test even if this one fails.
    """
    monkeypatch.setitem(Settings.model_config, "env_file", _REAL_ENV_FILE)


# ── Process-global logging reset ────────────────────────────────────
#
# `agent/server.py`'s module-level `app = create_app()` (needed for
# `uvicorn agent.server:app`) calls `logging_config.configure()` for real
# the moment the module is imported — often during collection, before any
# test's own fixtures run. Left alone, that leaves every `hippodb.*` logger
# non-propagating for the rest of the session, which then attracts pytest's
# own log-capture handlers onto them every phase (see `reset()`'s
# docstring). This has to be autouse and live here, not module-locally in
# test_logging_config.py — a fixture scoped to one file doesn't protect a
# different test module that runs afterward and reads the same global.


@pytest.fixture(autouse=True)
def _reset_hippodb_logging() -> Iterator[None]:
    logging_config.reset()
    yield
    logging_config.reset()


# ── PostgreSQL test container ──────────────────────────────────

_DOCKER_HINT = """Could not start a PostgreSQL test container, which needs a running Docker daemon.

Cradle v2.0.0 replaced the SQLite app database with PostgreSQL. There is no
in-process substitute, and these tests deliberately do not fall back to a fake:
that would leave the whole auth surface untested while the run still looked green.

Start Docker and re-run. Underlying error: {err}"""


@pytest.fixture(scope="session")
def postgres_url() -> Iterator[str]:
    """A throwaway PostgreSQL 17 container, with pgvector, shared by the whole session.

    Session-scoped because a container per test would dominate the suite's
    runtime; per-test isolation comes from ``_reset_tables`` instead. Fails
    rather than skips when Docker is absent -- a skip would quietly drop every
    app-database test along with the coverage it carries.
    """
    from testcontainers.community.postgres import PostgresContainer

    try:
        # C.UTF-8: text sorts by code point, as on the Alpine image before pgvector —
        # the same order everywhere, whatever the host libc (CRADLE-DECISIONS.md #107).
        container = PostgresContainer("pgvector/pgvector:pg17", driver=None).with_env(
            "POSTGRES_INITDB_ARGS", "--locale=C.UTF-8")
        container.start()
    except Exception as err:  # noqa: BLE001 — every docker failure tells the same story
        pytest.fail(_DOCKER_HINT.format(err=err), pytrace=False)
    try:
        yield container.get_connection_url()
    finally:
        container.stop()


# Every table the schemas own, truncated together. Naming them all in one
# statement avoids CASCADE, which would be a blunt instrument here: the point is
# to empty exactly what the suite created, not whatever happens to reference it.
_ALL_TABLES = (
    "users, sessions, audit_log, tenant_invitations, tenants, schedules, "
    "inbox_executions, inbox_messages, inbox_proposals, inbox_items, "
    "budget_alerts, seat_budgets, case_journal, seat_subscriptions, work_claims, seat_runs, "
    "preapproved_calls, seat_corrections, screen_fills, document_sections, "
    "principal_groups, group_capability_patterns, group_functions, data_restrictions, "
    "system_events, system_functions, groups, delegations, seat_ledger, position_holders, "
    "position_reporting, buddy_switches, buddy_withheld, buddy_budgets, "
    "positions, "
    "principals"
)


def _reset_tables(url: str) -> None:
    """Ensure every schema exists and every table is empty.

    Replaces the isolation a fresh ``tmp_path`` SQLite file used to provide for
    free. The authorization tables are included because ``ensure_principal``
    now writes on registration and login, so rows would otherwise accumulate
    across tests.
    """
    with psycopg.connect(url, row_factory=dict_row) as conn:
        db.init_schema(conn)
        authz_schema.init_schema(conn)
        audit_schema.init_schema(conn)
        # schema_migrations is deliberately not truncated below: it describes
        # the schema, not test data, and emptying it would re-apply every
        # migration on the next test.
        migrate.apply_migrations(conn)
        with conn.cursor() as cur:
            cur.execute(f"TRUNCATE {_ALL_TABLES}")
        conn.commit()


@pytest.fixture
def fresh_database(postgres_url: str) -> Iterator[str]:
    """A database of its own on the same container, dropped afterwards."""
    name = f"fresh_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(postgres_url, autocommit=True) as admin:
        admin.execute(f"CREATE DATABASE {name}")  # nosec B608
    try:
        yield postgres_url.rsplit("/", 1)[0] + f"/{name}"
    finally:
        with psycopg.connect(postgres_url, autocommit=True) as admin:
            admin.execute(f"DROP DATABASE {name} WITH (FORCE)")  # nosec B608


@pytest.fixture
def db_conn(postgres_url: str) -> Iterator[db.DbConn]:
    """A connection to empty tables, for tests exercising ``agent.db`` directly."""
    _reset_tables(postgres_url)
    with psycopg.connect(postgres_url, row_factory=dict_row) as conn:
        yield conn

# ── Settings fixtures ───────────────────────────────────────────────


@pytest.fixture
def single_settings() -> Settings:
    """Settings for a single-fabric agent — auth surface is absent."""
    return Settings(
        agent_name="TestAgent",
        agent_hostname="behaviol.test.testagent",
        agent_languages="en",
        fabric_strategy="single",
        jwt_secret="test-secret-with-enough-length-to-be-secure-32",
        bcrypt_rounds=4,  # fast hashing for tests
    )


@pytest.fixture
def per_user_settings(postgres_url: str) -> Settings:
    """Settings for a per-user agent — auth surface enabled, against the container.

    Tables are emptied before the test so each one starts from a known state.
    """
    _reset_tables(postgres_url)
    return Settings(
        agent_name="TestAgent",
        agent_hostname="behaviol.test.testagent",
        agent_languages="en",
        fabric_strategy="per-user",
        app_db_url=postgres_url,
        jwt_secret="test-secret-with-enough-length-to-be-secure-32",
        bcrypt_rounds=4,  # fast hashing for tests
        jwt_ttl_hours=1,
    )


# ── Fake seeder ──────────────────────────────────────────────────────


def fake_seed(settings: Settings, *, user_id: str | None = None) -> dict[str, Any]:
    """Stand-in for ``scripts.seed_load.run`` — never touches HippoDb."""
    return {"fabric": f"fake-fabric-{user_id}", "existing": 0, "loaded": 0, "skipped": 0}


# ── App / client fixtures ───────────────────────────────────────────


@pytest.fixture
def client(single_settings: Settings) -> Iterator[TestClient]:
    """Default client = single-fabric variant. Per-user tests use ``per_user_client``."""
    with TestClient(create_app(single_settings)) as c:
        yield c


@pytest.fixture
def per_user_client(per_user_settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(per_user_settings, seed_fn=fake_seed)) as c:
        yield c


# ── Event bus stand-in ──────────────────────────────────────────────


class ListBus:
    """A bus that just keeps what it is given, synchronously."""

    name = "list"

    def __init__(self) -> None:
        self.published: list[Event] = []

    def publish(self, event: Event) -> None:
        self.published.append(event)

    def subscribe(self, subscription: Subscription) -> None: ...
    def start(self) -> None: ...
    def close(self, timeout: float = 5.0) -> None: ...

    @property
    def outcomes(self) -> list[tuple[str, str]]:
        return [(e.header.capability, e.header.outcome) for e in self.published]


@pytest.fixture
def bus() -> Iterator[ListBus]:
    """A ``ListBus`` installed as the process bus for the test's duration."""
    previous = emission.installed()
    b = ListBus()
    emission.install(b)
    yield b
    emission.install(previous)
