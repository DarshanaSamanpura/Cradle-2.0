"""``make audit`` Task 10 — frontend conformance for the screens projects build.

DERIVED FROM docs/guides/FRONTEND-CONFORMANCE.md and CRADLE-DECISIONS.md #37.

Cradle ships no authorization or virtual employee screens: each project builds
its own, using shared building blocks (``lib/api.ts`` ``apiRequest``,
``<Refusal>``, ``useAccessMutation``, ``lib/inbox.ts``, ``lib/setup.ts``,
``<RuleText>``, ``<CaseRef>``, ``<ProposalCard>``, ``SeatGate``,
``useCan``/``RequireCapability``).
These checks fail the build when a screen goes around them. They read the code,
so they catch mistakes, not a determined bypass — the server already refuses
anything unauthorised whatever the UI does.

Only *screen* files are checked: ``frontend/src`` minus the building blocks
themselves (``lib/``, ``types/``, the shared components) and tests. F1–F4 always
run; F5–F7 once a screen uses either UI's endpoints or types; F8–F11 once one
uses ``/api/org``, ``/api/inbox``, ``/api/process`` or their types. Route rules
(F5, F7) look at each guarded route, counting a guard on the route, on a parent
``<Route>`` it is nested in, or on an element wrapped around it.

A line may opt out with ``// conformance-ignore F<n>: <reason>`` on the line or
the one above. The reason is required, and every opt-out is printed, so it is
reviewed rather than silent.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

GUIDE = "docs/guides/FRONTEND-CONFORMANCE.md"
DEFAULT_GUARDED = ("/admin", "/org", "/agents", "/inbox", "/process")

_SRC = "frontend/src/"
_BLOCKS = {
    "components/Refusal.tsx", "components/RequireCapability.tsx", "components/SeatGate.tsx",
    "components/SeatChooser.tsx", "components/RuleText.tsx", "components/CaseRef.tsx",
    "components/ProposalCard.tsx",
}
_IGNORE = re.compile(r"conformance-ignore\s+(F\d+)\s*(?::\s*(.*\S))?")
_AUTHZ_USE = re.compile(r"/api/admin|types/authz")
_VE_USE = re.compile(r"/api/(org|inbox|process)\b|types/(org|inbox|process)\b|lib/(inbox|setup)\b")
_METHOD_WRITE = re.compile(r"""method\s*:\s*["'`](PUT|POST|PATCH|DELETE)["'`]""")
_ACCESS_WRITE = re.compile(r"/api/admin/|/holders/|/delegations/")


@dataclass(frozen=True)
class Screen:
    """One screen file: its path under frontend/src, its code with comments
    blanked (line numbers kept), and its raw lines (for opt-outs)."""

    path: str
    code: str
    raw: list[str]

    def lines(self) -> Iterable[tuple[int, str]]:
        return enumerate(self.code.splitlines(), start=1)


def _strip_comments(source: str) -> str:
    """Comments blanked, newlines kept. A ``//`` inside a string (a URL) stays:
    only one at the start of a line or after whitespace starts a comment."""
    source = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group().count("\n"), source, flags=re.S)
    return "\n".join(re.sub(r"(^|\s)//.*$", r"\1", line) for line in source.splitlines())


def screens(ts_files: dict[str, str]) -> list[Screen]:
    out = []
    for raw_path, content in ts_files.items():
        path = raw_path.replace("\\", "/")
        rel = path.split(_SRC, 1)[1] if _SRC in path else path
        if (rel.startswith(("lib/", "types/", "components/ui/")) or rel in _BLOCKS
                or re.search(r"\.test\.tsx?$", rel) or rel.endswith(".d.ts")):
            continue
        out.append(Screen(rel, _strip_comments(content), content.splitlines()))
    return out


def _opt_out(screen: Screen, line: int, rule: str) -> tuple[bool, str | None]:
    """Whether ``line`` is opted out of ``rule``; the reason, or None if missing."""
    for at in (line, line - 1):
        if 1 <= at <= len(screen.raw):
            m = _IGNORE.search(screen.raw[at - 1])
            if m and m.group(1) == rule:
                return True, m.group(2)
    return False, None


class _Findings:
    def __init__(self) -> None:
        self.failures: list[str] = []
        self.opt_outs: list[str] = []

    def add(self, screen: Screen, line: int, rule: str, text: str) -> None:
        ignored, reason = _opt_out(screen, line, rule)
        where = f"frontend/src/{screen.path}:{line}"
        if ignored and reason:
            self.opt_outs.append(f"Task 10 {rule} opted out at {where}: {reason}")
            return
        if ignored:
            text += " (the conformance-ignore comment has no reason, so it does not count)"
        self.failures.append(f"Task 10 {rule} [{where}]: {text} See {GUIDE}#{rule.lower()}.")


# ── The rules ────────────────────────────────────────────────────────

def _each_line(pattern: re.Pattern[str], rule: str, text: str,
               only: Callable[[Screen], bool] = lambda s: True) -> Callable[[list[Screen], _Findings], None]:
    def check(all_screens: list[Screen], found: _Findings) -> None:
        for screen in all_screens:
            if not only(screen):
                continue
            for n, line in screen.lines():
                if pattern.search(line):
                    found.add(screen, n, rule, text)
    return check


_tsx = lambda s: s.path.endswith(".tsx")  # noqa: E731 — a one-line predicate

# An error's wording, as screens name it: `err`, `e`, `error`, `mutation.error`,
# `grantError`… — so a domain field called `detail` or `message` is left alone.
_ERR = r"(?:\b(?:err|e|ex)\b|\w*[Ee]rr(?:or)?\b)\s*[?!]?"


def _either(rule: str, text: str, always: re.Pattern[str], scoped: re.Pattern[str],
            scope: re.Pattern[str], only: Callable[[Screen], bool] = lambda s: True,
            unless: re.Pattern[str] | None = None,
            ) -> Callable[[list[Screen], _Findings], None]:
    """A line breaks ``rule`` when it matches ``always``, or ``scoped`` in a file
    that uses ``scope`` — so a generic pattern ("…/messages", "cases/") only
    counts where the virtual employee types are in play. Text matching ``unless``
    is taken out of the line first."""
    def check(all_screens: list[Screen], found: _Findings) -> None:
        for screen in all_screens:
            if not only(screen):
                continue
            in_scope = bool(scope.search(screen.code))
            for n, line in screen.lines():
                if unless is not None:
                    line = unless.sub("", line)
                if always.search(line) or (in_scope and scoped.search(line)):
                    found.add(screen, n, rule, text)
    return check

F1 = _each_line(re.compile(r"""\bfetch\s*\(\s*(["'`]/api|`\$\{[^}]*\}/api)"""), "F1",
                "calls the backend with fetch; use apiRequest from lib/api.ts, so a refusal "
                "keeps the server's detail and code.")
F2 = _each_line(re.compile(
    _ERR + r"""\.(detail|message)\s*(===|!==|==|!=)"""
    + "|" + _ERR + r"""\.(detail|message)(\s*\.\s*\w+\(\s*\))*\s*\.\s*(includes|startsWith|endsWith|match|indexOf)\s*\("""
    + r"""|\.test\(\s*""" + _ERR + r"""\.(detail|message)\s*\)"""
    + r"""|switch\s*\(\s*""" + _ERR + r"""\.(detail|message)\s*\)"""), "F2",
    "branches on an error's wording; branch on err.status or err.code (isSeatRequired), "
    "which do not change when the sentence does.")
F3 = _each_line(re.compile(r"\{[^{}]*" + _ERR + r"\.(detail|message)\b[^{}]*\}"), "F3",
                "renders an error's detail or message itself (an ApiError's message is "
                "'403 <detail>'); use <Refusal error={...} />, which also says only "
                "'Not found.' for a 404.", only=_tsx)

F4_PATTERN = re.compile(r"\.capabilities\s*(\?\.)?\s*\.?\s*(includes|some|every|indexOf|find|filter)\s*\(")


def F4(all_screens: list[Screen], found: _Findings) -> None:
    for screen in all_screens:
        if "useEntitlements" not in screen.code:
            continue
        for n, line in screen.lines():
            if F4_PATTERN.search(line):
                found.add(screen, n, "F4", "reads the caller's capabilities directly; use useCan(capability) "
                          "or RequireCapability, and never compute reach or roles in the client.")


@dataclass(frozen=True)
class _Route:
    """One ``<Route>`` element: where it starts, its path, and whether it or
    anything around it carries RequireCapability / SeatGate."""

    start: int
    path: str | None
    guards: frozenset[str]


_GUARDS = ("RequireCapability", "SeatGate")


def _tag_end(code: str, start: int) -> tuple[int, bool]:
    """The end of the JSX tag opening at ``start`` (braces aware), and whether it self-closes."""
    depth, i = 0, start
    while i < len(code):
        ch = code[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif ch == ">" and depth == 0:
            return i + 1, code[i - 1] == "/"
        i += 1
    return len(code), True


def _wrapper_spans(code: str, name: str) -> list[tuple[int, int]]:
    """Where ``<name …>…</name>`` encloses other markup — a guard around a block of routes."""
    spans: list[tuple[int, int]] = []
    stack: list[int] = []
    for m in re.finditer(rf"<{name}\b|</{name}\s*>", code):
        if m.group().startswith("</"):
            if stack:
                spans.append((stack.pop(), m.end()))
        else:
            end, closed = _tag_end(code, m.start())
            if not closed:
                stack.append(m.start())
    return spans


def _routes(code: str) -> list[_Route]:
    """Every ``<Route>``, with the guards on it, on a parent ``<Route>`` it is
    nested in, or on an element wrapped around it."""
    wrappers = {g: _wrapper_spans(code, g) for g in _GUARDS}
    out: list[_Route] = []
    parents: list[frozenset[str]] = []
    for m in re.finditer(r"<Route\b|</Route\s*>", code):
        if m.group().startswith("</"):
            if parents:
                parents.pop()
            continue
        end, closed = _tag_end(code, m.start())
        tag = code[m.start():end]
        own = {g for g in _GUARDS if g in tag}
        around = {g for g, spans in wrappers.items() if any(a < m.start() < b for a, b in spans)}
        guards = frozenset(own | around | set().union(*parents) if parents else own | around)
        path = re.search(r"""\bpath\s*=\s*\{?\s*["'`]([^"'`]+)["'`]""", tag)
        out.append(_Route(m.start(), path.group(1) if path else None, guards))
        if not closed:
            parents.append(guards)
    return out


def _guarded(path: str | None, prefixes: tuple[str, ...]) -> bool:
    return path is not None and any(path == g or path.startswith(g + "/") for g in prefixes)


def _object_routes(code: str) -> list[_Route]:
    """Routes written as objects (``createBrowserRouter([{ path, element }])``):
    each segment from one ``path:`` to the next."""
    starts = [m.start() for m in re.finditer(r"\bpath\s*:", code)]
    out = []
    for i, start in enumerate(starts):
        segment = code[start: starts[i + 1] if i + 1 < len(starts) else len(code)]
        m = re.match(r"""path\s*:\s*["'`]([^"'`]+)["'`]""", segment)
        out.append(_Route(start, m.group(1) if m else None,
                          frozenset(g for g in _GUARDS if g in segment)))
    return out


def _check_routes(all_screens: list[Screen], found: _Findings, guarded: tuple[str, ...],
                  guard: str, rule: str, text: str) -> None:
    for screen in all_screens:
        for route in _routes(screen.code) + _object_routes(screen.code):
            if _guarded(route.path, guarded) and guard not in route.guards:
                line = screen.code.count("\n", 0, route.start) + 1
                found.add(screen, line, rule, f"route {route.path} {text}")


def F5(all_screens: list[Screen], found: _Findings, guarded: tuple[str, ...]) -> None:
    _check_routes(all_screens, found, guarded, "RequireCapability", "F5",
                  "is not wrapped in RequireCapability; an unentitled user must be redirected, "
                  "not shown a screen that fails.")


def F6(all_screens: list[Screen], found: _Findings) -> None:
    writers = {s.path for s in all_screens if _ACCESS_WRITE.search(s.code) and _METHOD_WRITE.search(s.code)}
    stems = {Path(p).with_suffix("").as_posix() for p in writers}
    for screen in all_screens:
        if "useMutation(" not in screen.code:
            continue
        imported = re.findall(r"""from\s+["'](\.{1,2}/[^"']+)["']""", screen.code)
        base = Path(screen.path).parent
        uses = screen.path in writers or any(_norm(base / spec) in stems for spec in imported)
        if uses:
            n = next(i for i, line in screen.lines() if "useMutation(" in line)
            found.add(screen, n, "F6", "writes access (a grant, member, restriction, holder or "
                      "delegation) with useMutation; use useAccessMutation, so entitlements refresh.")


def _norm(path: Path) -> str:
    parts: list[str] = []
    for part in path.as_posix().split("/"):
        if part == "..":
            if parts:
                parts.pop()
        elif part not in (".", ""):
            parts.append(part)
    return "/".join(parts)


def F7(all_screens: list[Screen], found: _Findings, guarded: tuple[str, ...]) -> None:
    _check_routes(all_screens, found, guarded, "SeatGate", "F7",
                  "is not inside <SeatGate>; a person holding two seats would meet a 409 "
                  "instead of the seat choice.")
    if any("<SeatGate" in s.code for s in all_screens):
        return
    router = next((s for s in all_screens if "<Routes" in s.code or "createBrowserRouter" in s.code), None)
    if router is not None:
        n = next(i for i, line in router.lines() if "<Routes" in line or "createBrowserRouter" in line)
        found.add(router, n, "F7", "signed-in routes are not inside <SeatGate>; a person holding two "
                  "seats would meet a 409 instead of the seat choice.")


F8 = _either("F8", "sends an inbox decision or message itself; use useDecideItem / useSendMessage "
             "from lib/inbox.ts, which always send the version on screen.",
             always=re.compile(r"""["'`][^"'`]*inbox[^"'`]*/(decision|messages)\b"""),
             scoped=re.compile(r"""/(decision|messages)["'`]"""),
             scope=re.compile(r"types/inbox|lib/inbox"))
F9 = _each_line(re.compile(
    # Only kinds no other type shares: map edges have "limit", inbox items "budget".
    r"""\.kind\s*(===|==)\s*["'`](delegate|revoke|ask_first|subscribe|unsubscribe|deadline|describe)["'`]"""
    r"""|case\s+["'`](ask_first|unsubscribe|delegate|revoke|subscribe|deadline|describe)["'`]|/conversation["'`]"""), "F9",
    "handles setup proposals itself; apply them with applyProposals and talk with useConverse "
    "(lib/setup.ts).")
F10 = _either("F10", "shows a limit or filter expression on its own; use <RuleText sentence=... "
              "expression=... />, so the approved sentence comes first.",
              always=re.compile(r"(?!)"),  # a `condition` is only a limit where agent seats are in play
              scoped=re.compile(r"(?<![=\w])\{\s*[\w.?!]+\.(condition|filter)\s*\}"),
              scope=re.compile(r"types/(org|inbox|process)|lib/(setup|inbox)"), only=_tsx)
F11 = _either("F11", "links a case itself; use <CaseRef caseRef=... />, which never links a record "
              "shown as '(not visible to you)'.",
              always=re.compile(r"""["'`](?![^"'`]*/api/)[^"'`]*process/cases/"""),  # a link, not a fetch
              scoped=re.compile(r"""(to|href)\s*=\s*\{?\s*["'`][^"'`]*cases/"""),
              scope=re.compile(r"types/(process|inbox)|lib/inbox"),
              # Registering the case page is not a link to a case (the pilot's F32).
              unless=re.compile(r"""\bpath\s*[=:]\s*\{?\s*(["'`])[^"'`]*\1"""))


# ── Entry points ─────────────────────────────────────────────────────

def _config(frontend_dir: Path | None) -> tuple[str, ...]:
    if frontend_dir is None:
        return DEFAULT_GUARDED
    path = frontend_dir / "conformance.json"
    if not path.exists():
        return DEFAULT_GUARDED
    data = json.loads(path.read_text(encoding="utf-8"))
    prefixes = data.get("guardedPrefixes", DEFAULT_GUARDED)
    return tuple(str(p).rstrip("/") for p in prefixes)


def check(ts_files: dict[str, str], guarded: tuple[str, ...] = DEFAULT_GUARDED) -> tuple[list[str], list[str]]:
    """``(failures, opt_outs)`` for these files."""
    all_screens = screens(ts_files)
    found = _Findings()
    for rule in (F1, F2, F3, F4):
        rule(all_screens, found)
    ve = any(_VE_USE.search(s.code) for s in all_screens)
    if ve or any(_AUTHZ_USE.search(s.code) for s in all_screens):
        F5(all_screens, found, guarded)
        F6(all_screens, found)
        F7(all_screens, found, guarded)
    if ve:
        for rule in (F8, F9, F10, F11):
            rule(all_screens, found)
    return found.failures, found.opt_outs


def run(ts_files: dict[str, str], frontend_dir: Path | None = None) -> list[str]:
    """Task 10 failures, for ``audit_hardening.run_audit``."""
    return check(ts_files, _config(frontend_dir))[0]


def opt_outs(ts_files: dict[str, str], frontend_dir: Path | None = None) -> list[str]:
    """Every honoured opt-out, printed by ``make audit`` whether it passes or not."""
    return check(ts_files, _config(frontend_dir))[1]
