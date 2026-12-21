"""Import the project's starting org chart, once, and bind its positions to groups.

Run: ``make org-import EMAIL=admin@x.com TEMPLATE=<key>`` — after
``make authz-grant`` has appointed that administrator and the project's role
groups (AGENT.md §10 → Roles and groups) exist.

DERIVED FROM AGENT.md §3 → Organization and agents, docs/templates/
development-plan-template.md ("Organization and agents") and CRADLE-DECISIONS.md #29, #48.

The starting chart lives in AGENT.md; the development plan turns it into an org
template, ``backend/agent/org_templates/<key>.json``. This script copies that
template into the database **as the administrator**, through the same
capabilities a person would use — ``org_template:import``, then
``authz_member:add`` to put each position into the groups its template entry
suggests — so the authorization checks, events and audit trail are the usual
ones. After that the database is the live chart and people change it in the app.

Safe to run again: a template already in the chart is not imported twice, and
group bindings that exist are left alone — so it can be re-run once groups are
created, to bind the ones that were missing.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from agent import db, paging, transactions
from agent.authz import Principal, declarations
from agent.authz.cache import PermissionCache
from agent.authz.decisions import pool_holdings_loader, pool_principal_loader, pool_resolver
from agent.org_templates import load_templates
from agent.services import authz_admin, org_chart
from agent.services.errors import Conflict, NotFound, Refused
from agent.settings import Settings


class OrgImportError(Exception):
    """Something the operator has to fix, reported without a traceback."""


@dataclass
class Report:
    template: str
    imported: bool
    positions: int
    bound: list[tuple[str, str]] = field(default_factory=list)
    missing_groups: list[str] = field(default_factory=list)


def administrator(conn: db.DbConn, cache: PermissionCache, email: str) -> Principal:
    """The registered person behind ``email``, outside any seat, with permissions."""
    user = db.get_user_by_email(conn, email)
    if user is None:
        raise OrgImportError(f"no user registered as {email!r} — register, then make authz-grant")
    stored = cache.principal(user.id)
    if stored is None:
        raise OrgImportError(f"{email} has never signed in — sign in once, then run this again")
    if cache.holdings(stored.id):
        raise OrgImportError(f"{email} holds a seat on the chart; the starting chart is imported "
                           "by an administrator outside it, before anyone is appointed")
    return stored.with_permissions(cache.resolve(stored))


def import_chart(admin: Principal, key: str) -> Report:
    """Import template ``key`` unless it is already in the chart, then bind every
    position from it to the groups its template entry suggests that exist."""
    template = load_templates().get(key)
    if template is None:
        raise OrgImportError(f"no org template {key!r} in backend/agent/org_templates/")
    prefix = f"{template.ref}:"
    chart = org_chart.get_chart(admin)
    imported = not any((p["template_ref"] or "").startswith(prefix) for p in chart)
    if imported:
        try:
            org_chart.import_template(admin, key)
        except (Conflict, Refused, NotFound) as err:
            raise OrgImportError(f"the chart refused the import: {err}") from None
        chart = org_chart.get_chart(admin)
    ours = {p["template_ref"].removeprefix(prefix): p for p in chart
            if (p["template_ref"] or "").startswith(prefix) and p["retired_at"] is None}
    groups = {g["name"]: g["id"]
              for g in paging.every(lambda page: authz_admin.list_groups(admin, page))}
    report = Report(template=template.ref, imported=imported, positions=len(ours))
    for position in template.positions:
        row = ours.get(position.key)
        if row is None:  # retired since the import
            continue
        for name in position.groups:
            if name not in groups:
                report.missing_groups.append(name)
                continue
            authz_admin.add_member(admin, groups[name], row["id"])  # idempotent
            report.bound.append((position.title, name))
    report.missing_groups = sorted(set(report.missing_groups))
    return report


@contextmanager
def _system(settings: Settings) -> Iterator[tuple[db.DbPool, PermissionCache]]:
    """The pool, permission lookups and event bus the backend would have, for one run —
    so the import is checked, published and audited exactly as from the app."""
    from agent import events
    from scripts.authz_grant import _prepare

    pool = db.create_pool(settings.app_db_url, min_size=1, max_size=2)
    with pool.connection() as conn:
        _prepare(conn)
    cache = PermissionCache(pool_resolver(pool), pool_principal_loader(pool),
                            load_holdings=pool_holdings_loader(pool), max_size=0)
    bus = events.make_event_bus(settings, cache.resolve)
    sink = events.make_audit_sink(settings.audit_sink, pool)
    if sink is not None:
        def fields(capability: str) -> tuple[str, ...]:
            spec = declarations().get(capability)
            return spec.audit_fields if spec is not None else ()

        bus.subscribe(events.Subscription(
            name="audit", owner=events.SystemOwner("audit"),
            handler=events.audit_subscriber(sink, events.AuditTransformer(fields))))
    bus.start()
    events.install(bus)
    transactions.install_pool(pool)
    try:
        yield pool, cache
    finally:
        transactions.install_pool(None)
        events.install(None)
        bus.close()
        pool.close()


def _print(report: Report) -> None:
    done = "imported" if report.imported else "already in the chart — not imported again"
    print(f"org-import: {report.template} {done} ({report.positions} positions).")
    for title, group in report.bound:
        print(f"  {title} → {group}")
    if report.missing_groups:
        print("org-import: these suggested groups do not exist yet: "
              f"{', '.join(report.missing_groups)}. Create them from AGENT.md §10 → Roles "
              "and groups, then run this again to bind them.", file=sys.stderr)


def _utf8_output() -> None:
    """Symbols such as ✓ ✗ → crash a cp1252 Windows console; write UTF-8 instead."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None and (stream.encoding or "").lower() != "utf-8":
            reconfigure(encoding="utf-8", errors="replace")


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    _utf8_output()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--email", required=True)
    parser.add_argument("--template", required=True)
    args = parser.parse_args(argv)
    s = settings or Settings()
    if not s.is_per_user:
        print("org-import: FABRIC_STRATEGY is not per-user — there is no org chart.",
              file=sys.stderr)
        return 2
    try:
        with _system(s) as (pool, cache):
            with pool.connection() as conn:
                admin = administrator(conn, cache, args.email)
            report = import_chart(admin, args.template)
    except OrgImportError as err:
        print(f"org-import: {err}", file=sys.stderr)
        return 1
    _print(report)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
