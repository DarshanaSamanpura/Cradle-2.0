"""``make audit`` Task 11 — a multi-tenant project verifies invited emails.

DERIVED FROM docs/protocols/HARDENING-TASKS.md Task 11 and CRADLE-DECISIONS.md #53.

People join a tenant by invitation, by email, once the application says the
email is verified (``agent/authz/tenancy.py``). Cradle leaves verifying it to the
application — a link, a code, single sign-on — and without a verifier installed
nobody joins at all. So a project whose AGENT.md §10 declares
``**Tenancy:** multi`` must install one; a single-tenant project needs none.

Also used by ``audit_agent_md.py``: once §10 is filled in, it must say which.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

TENANCY_VALUES = ("single", "multi")

_SECTION_10_RE = re.compile(r"^##\s+10\.[^\n]*\n(.*?)(?=^##\s+\d+\.|\Z)", re.MULTILINE | re.DOTALL)
_TENANCY_RE = re.compile(r"^\s*-\s*\*\*Tenancy:\*\*\s*`?([A-Za-z]+)", re.MULTILINE)

_INSTALL_CALL = "install_email_verifier("
# The seam itself defines the function; that is not a project installing one.
_SEAM = "agent/authz/tenancy.py"


def declared_tenancy(agent_md: str) -> str | None:
    """``single`` or ``multi`` from AGENT.md §10's ``**Tenancy:**`` line, else None."""
    section = _SECTION_10_RE.search(agent_md)
    if section is None:
        return None
    line = _TENANCY_RE.search(section.group(1))
    if line is None:
        return None
    value = line.group(1).lower()
    return value if value in TENANCY_VALUES else None


def verifier_installed(py_files: Mapping[str, str]) -> bool:
    """True if project code outside the seam calls ``install_email_verifier(``."""
    return any(_INSTALL_CALL in content for path, content in py_files.items()
               if not path.replace("\\", "/").endswith(_SEAM))


def run(agent_md: str, py_files: Mapping[str, str]) -> list[str]:
    if declared_tenancy(agent_md) != "multi" or verifier_installed(py_files):
        return []
    return [
        "Task 11 — AGENT.md §10 says Tenancy: multi, but no email verifier is installed. "
        "Invited people join a tenant only once the application has verified their email: "
        "call agent.authz.tenancy.install_email_verifier(verifier) at import, with the "
        "project's own check (a link, a code, single sign-on). Until then nobody joins by "
        "invitation. See docs/reference/AUTHORIZATION.md §3."
    ]
