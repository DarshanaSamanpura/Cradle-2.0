"""Fabric resolution — translate a request into a HippoDb fabric identifier.

Single-fabric agents always resolve to the same fabric name.
Per-user agents resolve to a user-scoped name so each user gets their own brain.
Both variants are prefixed with an environment+agent namespace so DEV, QA, and
PROD deployments sharing the same HippoDb server never collide.

Naming rules (all output is lowercase):
  FABRIC_NAME set     → "{fabric_name}_shared"  /  "{fabric_name}_user_{user_id}"
  FABRIC_NAME not set → "{app_env}_{agent_name}_shared"  /  "{app_env}_{agent_name}_user_{user_id}"

See docs/reference/FABRIC-NAMING.md for full rationale and examples.

The actual SDK calls happen in ``seed_load.py`` and the per-message agent
loop. This module just owns the naming rule so there is exactly one place
to look when the rule changes.
"""

from __future__ import annotations

import re

from agent.settings import Settings

# AGENT_NAME is the product's display name ("Garage Desk"); a fabric name takes
# only lowercase letters, digits, '-' and '_'. Names already made of those are
# unchanged by this, so existing fabrics keep their names.
_NOT_FABRIC = re.compile(r"[^a-z0-9_-]+")


def _fabric_base(settings: Settings) -> str:
    """Return the lowercase namespace prefix for this deployment."""
    if settings.fabric_name:
        return settings.fabric_name.lower()
    return _NOT_FABRIC.sub("_", f"{settings.app_env}_{settings.agent_name}".lower()).strip("_")


def resolve_fabric_name(settings: Settings, user_id: str | None = None) -> str:
    """Return the HippoDb fabric name for this request.

    Single-fabric: ``{base}_shared``
    Per-user:      ``{base}_user_{user_id}`` — user_id is required.
    """
    base = _fabric_base(settings)
    if not settings.is_per_user:
        return f"{base}_shared"
    if not user_id:
        raise ValueError(
            "fabric_strategy=per-user requires user_id; got None. "
            "This usually means an endpoint forgot to require auth."
        )
    return f"{base}_user_{user_id}".lower()


def shared_fabric_name(settings: Settings) -> str:
    """The fabric name used by single-fabric agents."""
    return f"{_fabric_base(settings)}_shared"
