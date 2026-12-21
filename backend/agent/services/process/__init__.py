"""The work as a workflow — the process map, one case's story, and bottlenecks.

DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md §9 and VIRTUAL-EMPLOYEES.md §5a.

All three are derived from the system rather than drawn: the map from
capabilities, delegations, subscriptions and the chart; the case view from the
case journal, the audit log and the inbox; bottlenecks from the seats' piles and
open items. Data only — the screens are the frontend phase's. Keys are prefixed
``org_`` so the first administrator receives them with the chart.
"""

from __future__ import annotations

from agent.services.process.bottlenecks import get_bottlenecks
from agent.services.process.cases import get_case
from agent.services.process.map import get_process_map

__all__ = ["get_bottlenecks", "get_case", "get_process_map"]
