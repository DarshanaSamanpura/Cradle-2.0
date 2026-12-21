"""FastAPI app — the agent's HTTP + SSE surface.

DERIVED FROM AGENT.md §8 (Interfaces). This module is the composition root
only: it builds Settings/handler/seed, stashes them on ``app.state``, and
mounts one router per API domain from ``agent/routes/``. It does not
define route bodies itself — route handlers are top-level functions in
``agent/routes/*.py`` that read ``app.state`` via ``Depends`` (see
``agent/routes/dependencies.py``). See ``backend/CLAUDE.md`` → "Folder
structure" for why: a factory that defines route handlers as nested
closures grows in cyclomatic complexity with every route added (ruff's
mccabe check sums nested-function branches into the enclosing function),
which is exactly what happened here before this module was split up.

Both fabric variants share the same routers — see ``agent/routes/auth_routes.py``:
- single:   /api/register and /api/login are absent (auth not enforced)
- per-user: /api/register, /api/login enabled; /api/me requires JWT

The mode is read from ``settings.fabric_strategy`` so toggling it is a
single ``.env`` edit (or a ``make init`` re-run).
"""

from __future__ import annotations

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from agent import __version__, business_time, db, discovery, migrate, transactions
from agent import events as events_mod
from agent.authz import compute, event_rate
from agent.authz import registry as authz_registry
from agent.authz import schema as authz_schema
from agent.authz.cache import PermissionCache
from agent.authz.capabilities import declarations
from agent.authz.decisions import (
    pool_holdings_loader,
    pool_principal_loader,
    pool_resolver,
    set_agent_scheduling,
)
from agent.authz.listener import AuthzListener
from agent.chat import ChatHandler, make_handler
from agent.events import audit
from agent.jobs import Job, JobRunner
from agent.logging_config import configure as _configure_logging
from agent.role import PERSONA
from agent.routes import (
    agent_memory_routes,
    agent_oversight_routes,
    agent_seat_routes,
    agui_routes,
    auth_routes,
    authz_admin_routes,
    authz_routes,
    buddy_routes,
    health,
    inbox_routes,
    org_chart_routes,
    process_routes,
    schedule_routes,
    screen_routes,
    seat_routes,
)
from agent.routes import errors as route_errors
from agent.routes.correlation import CorrelationMiddleware
from agent.routes.dependencies import SeedFn
from agent.runtime.install import install_reference
from agent.screens import forms
from agent.seats import buddies, documents, screen_assistant
from agent.seats.runtime import SeatRuntime
from agent.services import org_schedules
from agent.settings import Settings, get_settings
from agent.toolkits.adapter import AgentAdapter
from scripts import seed_load

# LiteLLM fetches its model-cost map over the network on first use unless told
# to use the copy bundled in the package. pydantic-settings does not push .env
# values into os.environ, so a LITELLM_LOCAL_MODEL_COST_MAP line in .env never
# reaches LiteLLM — it has to be set here, in the entry point.
#
# Safe at import time despite LiteLLM not being imported yet: the SDK, and
# through it LiteLLM, is imported lazily inside agent.chat.make_handler, which
# runs later from create_app(). setdefault rather than assignment so an
# operator who deliberately exports a different value still wins.
#
# See docs/protocols/HARDENING-TASKS.md Task 1.
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

_log = logging.getLogger(__name__)


def _open_database(settings: Settings) -> db.DbPool | None:
    """The app-database pool with every schema applied, or None in single-fabric mode.

    Only per-user mode gets a pool. Single-fabric mode mounts no auth routes and
    never touches users/sessions, so demanding a reachable PostgreSQL there
    would break the default starter for no benefit -- `make dev` on a fresh
    clone still needs nothing but Python.

    The schema is applied here, once per process, rather than per request as the
    sqlite version did: against a network database that was a wasted round trip
    on every single login. The authorization and audit tables go up alongside
    the app ones — separate modules because they are separate concerns, one
    moment because they share a database.
    """
    if not settings.is_per_user:
        return None
    pool = db.create_pool(settings.app_db_url, max_size=settings.app_db_pool_size)
    with pool.connection() as conn:
        db.init_schema(conn)
        authz_schema.init_schema(conn)
        audit.init_schema(conn)
        # After the baseline DDL, which stays frozen: every change to an
        # existing table is a numbered migration (agent/migrations/README.md).
        migrate.apply_migrations(conn)
        # Refuses to start when the registry is missing or unparseable. A
        # stale registry denies capabilities the code declares, which reads
        # as a permissions bug and is very hard to trace back to a file.
        capabilities, events = authz_registry.sync(conn)
        _log.info(
            "authz registry synced — capabilities: %s; events: %s",
            capabilities.summary(),
            events.summary(),
        )
    return pool


def _audit_fields(capability: str) -> tuple[str, ...]:
    """The return-value fields a capability declared for audit — none by default."""
    spec = declarations().get(capability)
    return spec.audit_fields if spec is not None else ()


def _start_permissions(
    settings: Settings, pool: db.DbPool | None
) -> tuple[PermissionCache | None, AuthzListener | None]:
    """How the process looks up principals and their permissions.

    Per-user mode keeps them in memory, invalidated by database triggers through
    the listener (CRADLE-DECISIONS.md #5); the cache stays bypassed until the listener
    is connected. ``AUTHZ_CACHE_SIZE=0`` runs no listener and never stores, so
    every lookup reads the database. Single-fabric mode has no database at all.
    """
    if pool is None:
        return None, None
    cache = PermissionCache(pool_resolver(pool), pool_principal_loader(pool),
                            load_holdings=pool_holdings_loader(pool),
                            max_size=settings.authz_cache_size)
    if settings.authz_cache_size == 0:
        _log.info("authz cache off — every permission lookup queries the database")
        return cache, None
    listener = AuthzListener(settings.app_db_url, cache)
    listener.start()
    return cache, listener


def _start_event_bus(
    settings: Settings, pool: db.DbPool | None, resolver: events_mod.PermissionResolver | None
) -> events_mod.EventBus:
    """Build the bus, attach the audit sink, and make it the one ``@requires`` emits to.

    Installed in single-fabric mode too, where it has no audit subscriber: the
    in-memory bus costs nothing, and an agent that later grows capabilities
    should not find its events logged as lost for want of a bus. Without a pool
    there is also no permission resolver, so only system subscribers can exist.
    """
    bus = events_mod.make_event_bus(settings, resolver)
    sink = events_mod.make_audit_sink(settings.audit_sink, pool)
    if sink is not None:
        bus.subscribe(events_mod.Subscription(
            name="audit",
            owner=events_mod.SystemOwner("audit"),
            handler=events_mod.audit_subscriber(
                sink, events_mod.AuditTransformer(_audit_fields)
            ),
        ))
    bus.start()
    events_mod.install(bus)
    _log.info("event bus started — %s, audit: %s", bus.name,
              "on" if sink is not None else "off")
    return bus


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Own the process-lifetime resources: the database pool and the event bus.

    ``@transactional`` draws from the same pool, installed alongside the bus.

    Defined at module level rather than inside create_app(): ruff's mccabe check
    sums a nested function's branches into the enclosing one, which is exactly
    how create_app() failed its own complexity gate before the routes/ split
    (see backend/CLAUDE.md). Reading Settings off app.state is safe because
    create_app() assigns it before the app is ever started.

    Shutdown runs in reverse — see ``_shutdown``.
    """
    settings: Settings = app.state.settings
    pool = _open_database(settings)
    principals, listener = _start_permissions(settings, pool)
    try:
        bus = _start_event_bus(settings, pool, principals.resolve if principals is not None else None)
    except Exception:
        _shutdown(None, listener, pool)
        raise
    app.state.db_pool = pool
    app.state.event_bus = bus
    # Requests build their Principal through this — see routes/identity.py.
    app.state.principals = principals
    transactions.install_pool(pool)
    if pool is not None:
        _ensure_screen_assistants()
        _ensure_buddies()
    seats = _start_seat_runtime(settings, principals, bus)
    app.state.seat_runtime = seats
    uninstall = install_reference(settings) if seats is not None else None
    jobs = _start_jobs(settings, pool, seats)
    try:
        yield
    finally:
        if seats is not None:
            seats.stop()
        if uninstall is not None:
            uninstall()
        if jobs is not None:
            jobs.stop()
        transactions.install_pool(None)
        events_mod.install(None)
        _shutdown(bus, listener, pool)


def _ensure_screen_assistants() -> None:
    """Every company with a System Administrator has its Screen Assistant
    (CRADLE-DECISIONS.md #98, #99). A failure is logged; the app starts."""
    try:
        opened = screen_assistant.ensure_screen_assistants()
    except Exception:
        _log.exception("could not open the companies' Screen Assistants")
        return
    if opened:
        _log.info("opened %d Screen Assistant(s)", opened)


def _ensure_buddies() -> None:
    """Every person's buddy, in step with the chart and the switches
    (CRADLE-DECISIONS.md #114). A failure is logged; the app starts."""
    try:
        done = buddies.ensure_buddies()
    except Exception:
        _log.exception("could not bring the buddies in step")
        return
    if done.opened or done.reopened or done.retired:
        _log.info("buddies: %d opened, %d reopened, %d retired",
                  done.opened, done.reopened, done.retired)


def _start_jobs(settings: Settings, pool: db.DbPool | None,
                seats: SeatRuntime | None) -> JobRunner | None:
    """The job runner, in per-user mode only — every job needs the database.
    Started after the pool is installed, stopped before it is uninstalled."""
    if pool is None:
        return None
    from agent.seats.runs import purge as purge_runs
    from agent.services.inbox._budgets import raise_budget_warnings
    from agent.services.inbox._deadlines import escalate_overdue

    jobs = [Job("inbox_deadlines", escalate_overdue),
            Job("budget_warnings", raise_budget_warnings),
            Job("run_retention", lambda: purge_runs(settings.seat_runs_keep_days))]
    if settings.audit_retention_days:
        from agent.events.retention import expire_audit

        jobs.append(Job("audit_retention", lambda: expire_audit(
            settings.audit_retention_days, settings.audit_retention_batch)))
    if seats is not None:
        from agent.seats.sweep import sweep

        jobs.append(Job("sweeps", lambda: sweep(
            seats, backoff_minutes=settings.seat_sweep_backoff_minutes,
            batch=settings.seat_sweep_batch,
            backoff_max_minutes=settings.seat_sweep_backoff_max_hours * 60)))
        from agent.seats.schedules import fire_due

        jobs.append(Job("schedules", lambda: fire_due(seats)))
        from agent.seats.lessons import hippo_client, teach_corrections

        teach_with = hippo_client(settings.hippodb_url, settings.hippodb_api_key)
        jobs.append(Job("teach_corrections", lambda: teach_corrections(teach_with)))
        from agent.runtime.embeddings import build_embedder
        from agent.seats.document_index import index_documents

        embedder = build_embedder(settings)
        jobs.append(Job("document_index", lambda: index_documents(embedder)))
    runner = JobRunner(jobs, settings.jobs_interval_seconds)
    runner.start()
    return runner


def _start_seat_runtime(settings: Settings, principals: PermissionCache | None,
                        bus: events_mod.EventBus) -> SeatRuntime | None:
    """The seat runtime, in per-user mode: one trusted system subscription routing
    every event to the seats subscribed to it, through the delivery gate per seat
    (EVENT-DRIVEN-WORK.md §5). Stopped before the bus, so no worker outlives it."""
    if principals is None:
        return None
    runtime = SeatRuntime(
        AgentAdapter(principals), events_mod.DeliveryGate(principals.resolve),
        workers=settings.seat_workers, queue_size=settings.seat_queue_size,
        lease_minutes=settings.seat_claim_lease_minutes,
        refresh_seconds=settings.seat_subscription_refresh_seconds,
    )
    # Looked up on every event rather than bound once, so the runtime's routing can
    # be wrapped — the tests drop and duplicate events this way.
    bus.subscribe(events_mod.Subscription(name="seat-runtime",
                                          owner=events_mod.SystemOwner("seat-runtime"),
                                          handler=lambda event: runtime.on_event(event)))
    runtime.start()
    return runtime


def _shutdown(
    bus: events_mod.EventBus | None, listener: AuthzListener | None, pool: db.DbPool | None
) -> None:
    """Reverse order of startup: the bus drains while the audit sink still has a
    pool and deliveries still have a resolver; then the listener; then the pool."""
    if bus is not None:
        bus.close()
    if listener is not None:
        listener.stop()
    if pool is not None:
        pool.close()


def create_app(
    settings: Settings | None = None,
    handler: ChatHandler | None = None,
    seed_fn: SeedFn | None = None,
) -> FastAPI:
    """Build the FastAPI app. Factory pattern → easy to test with custom Settings.

    ``handler`` lets tests inject a deterministic ChatHandler. Production
    builds use ``make_handler(settings)`` which returns ``EchoHandler`` by
    default and an SDK-backed handler when the env is configured.

    ``seed_fn`` lets tests inject a fake seeder for the per-user register
    endpoint's automatic fabric seeding (§5) so the unit suite never makes a
    real HippoDb call. Defaults to ``scripts.seed_load.run``.
    """
    s = settings or get_settings()
    problems = s.deployment_problems()
    if problems:
        raise RuntimeError(f"Refusing to start with APP_ENV={s.app_env}: " + " ".join(problems))
    h = handler or make_handler(s)
    seed = seed_fn or seed_load.run

    _configure_logging()  # idempotent — safe to call from tests and production alike

    app = FastAPI(
        title=f"{PERSONA.name} (Hipo Agent)",
        version=__version__,
        lifespan=_lifespan,
    )

    # Route handlers read these via Depends(...) in agent/routes/dependencies.py —
    # this is the only place per-app state gets assigned.
    app.state.settings = s
    app.state.handler = h
    app.state.seed_fn = seed

    app.add_middleware(CorrelationMiddleware)
    app.include_router(health.router)
    app.include_router(auth_routes.create_router(s))
    app.include_router(agui_routes.router if s.is_per_user else agui_routes.single_router)
    if s.is_per_user:  # principals exist only where there is an app database
        app.include_router(authz_routes.router)
        app.include_router(authz_admin_routes.router)
        app.include_router(org_chart_routes.router)
        app.include_router(agent_seat_routes.router)
        app.include_router(agent_memory_routes.router)
        app.include_router(agent_oversight_routes.router)
        app.include_router(inbox_routes.router)
        app.include_router(process_routes.router)
        app.include_router(seat_routes.router)
        app.include_router(schedule_routes.router)
        app.include_router(screen_routes.router)
        app.include_router(buddy_routes.router)
        set_agent_scheduling(s.agent_scheduling)
        org_schedules.configure(org_schedules.Limits(
            min_interval_minutes=s.schedule_min_interval_minutes,
            max_per_seat=s.schedule_max_per_seat,
            default_timezone=s.schedule_timezone))
        business_time.configure(s.business_timezone)
        compute.configure(s.compute_at_cap)
        screen_assistant.configure(screen_assistant.Config(
            s.screen_assistant, s.screen_assistant_calls_per_day))
        buddies.configure(buddies.Config(
            s.buddies, s.buddy_calls_per_day, s.buddy_outside_calls_per_day))
        event_rate.configure(event_rate.Limits(s.agent_events_per_minute,
                                               s.agent_events_breaker))
    # The project's fillable forms, checked: a wrong declaration stops startup (#101).
    forms.load()
    # The documents its seats know, read: a missing one stops startup (#103).
    documents.configure(s.knowledge_root)
    documents.load()
    # The project's own routes: every router in agent/routes/ that is not Cradle's
    # (CRADLE-DECISIONS.md #67). A project never edits this file.
    for _name, router in discovery.project_routers():
        app.include_router(router)
    discovery.check_unique_routes(app.routes)
    route_errors.install(app)

    return app


# Default app instance (uses get_settings()). Tests construct their own
# via create_app(settings=...).
app = create_app()
