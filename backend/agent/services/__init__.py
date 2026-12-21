"""Service layer — the single authorization enforcement point.

DERIVED FROM docs/reference/AUTHORIZATION.md §1.

HTTP routes and agent tools are both thin adapters over the functions in here.
Authorization is enforced once, at this layer, so neither path can drift from
the other and an agent cannot reach data by a route no reviewer checked.

**One package per domain, not one file.** A single `<domain>_service.py` becomes
the dumping ground this layering exists to prevent, so a domain is a package
split by responsibility:

    services/
      employee/
        __init__.py       the domain's public surface
        queries.py        reads
        commands.py       writes
        projections.py    column shaping for level-3 restrictions

Split further as `backend/CLAUDE.md`'s size thresholds bite — reconsider at 200
lines, split before committing at 350. Start with what a domain actually needs
and extract under pressure, not preemptively.

Every public function here:

1. takes ``principal: Principal`` as its first positional parameter, so calling
   one without deciding who is calling is a ``TypeError`` rather than a hole;
2. carries ``@requires("<resource>:<action>")``, which is its identity in the
   registry and what a group grants;
3. raises domain exceptions, never ``HTTPException`` — translating to a status
   code is the adapter's job, and a service that raised one could not be called
   from a tool.

Cradle itself ships no domains: this package is the structure and the
conventions. `make audit`'s service checks are no-ops until a project adds its
first one.
"""

from __future__ import annotations
