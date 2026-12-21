"""Organization chart templates — a ready-made chart per business domain.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §1 ("The enterprise this points
to") and DEVELOPMENT_PLAN Major Task 2b.

One JSON file per domain in this folder. A template is a starting point a
manager imports and then edits: importing copies its positions as ordinary
rows (``services/org_chart/templates.py``), never a live link, so improving a
template never restructures an organization already running on it.

A template carries structure, not authority. Positions name *suggested groups*
and plain-language *responsibilities*, never capability keys: Cradle ships no
business domain, so what ``ap_staff`` may actually do is each project's to map
to its own capabilities.

Every template marks exactly one human position ``"system_administrator": true``
— the one who runs the system (CRADLE-DECISIONS.md #98). It may be a position of
its own or one that also does other work, such as an owner who is also the
administrator.

Every file is validated when loaded, and a malformed one raises rather than
being skipped: a template that half-imports is worse than one that does not
load.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

TEMPLATES_DIR = Path(__file__).parent

#: The five recurring kinds of agent work (VIRTUAL-EMPLOYEES.md §1).
PATTERNS = frozenset({
    "intake_and_triage", "match_and_reconcile", "chase_and_coordinate", "watch_and_alert",
    "answering_and_acting",
})

_KEY = re.compile(r"^[a-z][a-z0-9_]*$")


class TemplateError(ValueError):
    """A template file that does not describe a valid chart."""


@dataclass(frozen=True)
class TemplatePosition:
    key: str
    title: str
    description: str
    reports_to: str | None
    seat_type: str
    responsibilities: tuple[str, ...]
    groups: tuple[str, ...] = ()
    pattern: str | None = None
    #: An agent seat's layer (CRADLE-DECISIONS.md #61): "business" or "system".
    layer: str = "business"
    #: The one human position that runs the system (CRADLE-DECISIONS.md #98).
    system_administrator: bool = False


@dataclass(frozen=True)
class Template:
    key: str
    name: str
    version: int
    description: str
    positions: tuple[TemplatePosition, ...]

    @property
    def ref(self) -> str:
        return f"{self.key}@{self.version}"

    def position(self, key: str) -> TemplatePosition:
        return next(p for p in self.positions if p.key == key)

    def branch(self, key: str) -> list[TemplatePosition]:
        """``key`` and everything beneath it, parents before children."""
        if key not in {p.key for p in self.positions}:
            raise TemplateError(f"{self.key} has no position {key!r}")
        out: list[TemplatePosition] = []
        frontier = [key]
        while frontier:
            current = frontier.pop(0)
            out.append(self.position(current))
            frontier.extend(p.key for p in self.positions if p.reports_to == current)
        return out

    @property
    def root(self) -> TemplatePosition:
        return next(p for p in self.positions if p.reports_to is None)

    @property
    def system_administrator(self) -> TemplatePosition:
        return next(p for p in self.positions if p.system_administrator)


def _text(raw: dict[str, Any], field: str, where: str) -> str:
    value = raw.get(field)
    if not isinstance(value, str) or not value.strip():
        raise TemplateError(f"{where}: {field} must be non-empty text")
    return value.strip()


def _strings(raw: dict[str, Any], field: str, where: str) -> tuple[str, ...]:
    value = raw.get(field, [])
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise TemplateError(f"{where}: {field} must be a list of non-empty text")
    return tuple(v.strip() for v in value)


def _place(raw: dict[str, Any], where: str, seat_type: str) -> tuple[str, bool]:
    """A position's layer, and whether it is the System Administrator."""
    layer = raw.get("layer", "business")
    if layer not in ("business", "system"):
        raise TemplateError(f"{where}: layer must be business or system")
    if seat_type == "human" and layer != "business":
        raise TemplateError(f"{where}: only agent seats have a layer")
    administrator = raw.get("system_administrator", False)
    if not isinstance(administrator, bool):
        raise TemplateError(f"{where}: system_administrator must be true or false")
    if administrator and seat_type != "human":
        raise TemplateError(f"{where}: the System Administrator is a human seat")
    return layer, administrator


def _position(raw: dict[str, Any], where: str) -> TemplatePosition:
    key = _text(raw, "key", where)
    if not _KEY.match(key):
        raise TemplateError(f"{where}: key {key!r} must be lowercase_with_underscores")
    where = f"{where} {key}"
    seat_type = raw.get("seat_type", "human")
    if seat_type not in ("human", "agent"):
        raise TemplateError(f"{where}: seat_type must be human or agent")
    pattern = raw.get("pattern")
    if seat_type == "agent" and pattern not in PATTERNS:
        raise TemplateError(f"{where}: an agent seat needs a pattern from {sorted(PATTERNS)}")
    if seat_type == "human" and pattern is not None:
        raise TemplateError(f"{where}: only agent seats have a pattern")
    groups = _strings(raw, "groups", where)
    if seat_type == "agent" and groups:
        raise TemplateError(f"{where}: agent seats get delegation, not groups")
    layer, administrator = _place(raw, where, seat_type)
    reports_to = raw.get("reports_to")
    if reports_to is not None and not isinstance(reports_to, str):
        raise TemplateError(f"{where}: reports_to must be a position key or null")
    return TemplatePosition(
        key=key, title=_text(raw, "title", where), description=_text(raw, "description", where),
        reports_to=reports_to, seat_type=seat_type,
        responsibilities=_strings(raw, "responsibilities", where), groups=groups,
        pattern=pattern, layer=layer, system_administrator=administrator,
    )


def _check_shape(key: str, positions: list[TemplatePosition]) -> None:
    keys = [p.key for p in positions]
    if len(set(keys)) != len(keys):
        raise TemplateError(f"{key}: position keys must be unique")
    by_key = {p.key: p for p in positions}
    roots = [p for p in positions if p.reports_to is None]
    if len(roots) != 1:
        raise TemplateError(f"{key}: a template has exactly one root, found {len(roots)}")
    for p in positions:
        if p.reports_to is not None and p.reports_to not in by_key:
            raise TemplateError(f"{key} {p.key}: reports_to {p.reports_to!r} is not a position")
        if p.reports_to is not None and by_key[p.reports_to].seat_type == "agent":
            raise TemplateError(f"{key} {p.key}: nothing reports to an agent seat")
    if roots[0].seat_type != "human":
        raise TemplateError(f"{key}: the root is a human seat")
    marked = sum(p.system_administrator for p in positions)
    if marked != 1:
        raise TemplateError(f'{key}: a template marks exactly one position '
                            f'"system_administrator": true, found {marked}')
    stranded = set(keys) - _reachable(positions, roots[0].key)
    if stranded:
        raise TemplateError(f"{key}: positions not under the root: {sorted(stranded)}")


def _reachable(positions: list[TemplatePosition], root: str) -> set[str]:
    """Keys reachable down the reporting lines from ``root`` — a cycle never is."""
    reached, frontier = {root}, [root]
    while frontier:
        current = frontier.pop()
        for p in positions:
            if p.reports_to == current and p.key not in reached:
                reached.add(p.key)
                frontier.append(p.key)
    return reached


def parse(raw: Any, expected_key: str) -> Template:
    """A template from its parsed JSON, validated. ``expected_key`` is its file name."""
    if not isinstance(raw, dict):
        raise TemplateError(f"{expected_key}: a template is a JSON object")
    key = _text(raw, "key", expected_key)
    if key != expected_key:
        raise TemplateError(f"{expected_key}: key {key!r} must match the file name")
    version = raw.get("version")
    if not isinstance(version, int) or version < 1:
        raise TemplateError(f"{key}: version must be a positive integer")
    raw_positions = raw.get("positions")
    if not isinstance(raw_positions, list) or not raw_positions:
        raise TemplateError(f"{key}: positions must be a non-empty list")
    positions = [_position(p if isinstance(p, dict) else {}, key) for p in raw_positions]
    _check_shape(key, positions)
    return Template(key=key, name=_text(raw, "name", key), version=version,
                    description=_text(raw, "description", key), positions=tuple(positions))


@cache
def load_templates(directory: Path = TEMPLATES_DIR) -> dict[str, Template]:
    """Every template in ``directory``, by key. Raises on the first invalid one."""
    out: dict[str, Template] = {}
    for path in sorted(directory.glob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as err:
            raise TemplateError(f"{path.name}: not valid JSON — {err}") from err
        template = parse(raw, path.stem)
        out[template.key] = template
    return out
