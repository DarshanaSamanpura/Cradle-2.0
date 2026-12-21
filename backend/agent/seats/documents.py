"""Documents a kind of seat knows: declared, read and split by heading.

DERIVED FROM CRADLE-DECISIONS.md #103 and #107. The project declares, in its own
``agent/knowledge.py`` (Cradle ships none, so an upgrade never replaces it)::

    KNOWLEDGE = {
        "screen_assistant": ["docs/manual"],           # a seat kind
        "garage:ap_clerk": ["docs/supplier-policy.md"],  # a template position
    }

A key is a seat kind or a template position (``<template>:<key>``, any version);
a path is a Markdown file or a folder of them, relative to ``KNOWLEDGE_ROOT``
(default: the repository holding ``backend/``). Startup refuses a path that does
not exist or holds nothing.

Each document is split by heading; a section is named by its headings
("Estimates › Pricing a job") and fingerprinted. The sections are searched from
the documents, never kept in a seat's memory (#107): ``agent/seats/document_index.py``
indexes them and ``agent/runtime/document_tools.py`` gives seats the tools.
"""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SEPARATOR = " › "
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)")


class DocumentError(RuntimeError):
    """A declared document is wrong; raised at startup."""


@dataclass(frozen=True)
class Section:
    doc: str  # the file, relative to the root
    section: str  # "Estimates › Pricing a job"
    body: str
    fingerprint: str


_root = Path(__file__).resolve().parents[3]


def configure(root: Path | None) -> None:
    """Set at startup from ``KNOWLEDGE_ROOT``; None keeps the repository root."""
    global _root
    if root is not None:
        _root = root.resolve()


def declared() -> dict[str, list[str]]:
    """The project's ``KNOWLEDGE``, from ``agent/knowledge.py`` if it has one."""
    if importlib.util.find_spec("agent.knowledge") is None:
        return {}
    module = importlib.import_module("agent.knowledge")
    return {str(k): list(v) for k, v in dict(getattr(module, "KNOWLEDGE", {})).items()}


# ── Splitting a document ────────────────────────────────────────────


def _name(path: Path) -> str:
    stem = path.stem.replace("-", " ").replace("_", " ").strip()
    return stem[:1].upper() + stem[1:]


def _fingerprint(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def split(text: str, doc: str, default_name: str) -> list[Section]:
    """``text`` split by heading. The first level-1 heading names the document
    (``default_name`` otherwise); each section is named by the headings above it,
    and a section with no text of its own is left out."""
    title = default_name
    parts: list[tuple[list[str], list[str]]] = [([], [])]
    stack: list[tuple[int, str]] = []
    fenced = False
    titled = False
    for line in text.replace("\r\n", "\n").split("\n"):
        if _FENCE.match(line):
            fenced = not fenced
        heading = None if fenced else _HEADING.match(line)
        if heading is None:
            parts[-1][1].append(line)
            continue
        level, words = len(heading.group(1)), heading.group(2)
        if level == 1 and not titled:
            title, titled = words, True
            parts.append(([], []))
            continue
        stack = [(lv, w) for lv, w in stack if lv < level] + [(level, words)]
        parts.append(([w for _, w in stack], []))
    sections: list[Section] = []
    seen: dict[str, int] = {}
    for path, lines in parts:
        body = "\n".join(lines).strip()
        if not body:
            continue
        name = SEPARATOR.join([title, *path])
        seen[name] = seen.get(name, 0) + 1
        if seen[name] > 1:
            name = f"{name} ({seen[name]})"
        sections.append(Section(doc, name, body, _fingerprint(f"{name}\n{body}")))
    return sections


def _files(path: str) -> list[Path]:
    full = (_root / path).resolve()
    if not full.is_relative_to(_root):
        raise DocumentError(f"{path!r} is outside KNOWLEDGE_ROOT")
    if full.is_dir():
        return sorted(full.rglob("*.md"))
    if full.is_file():
        return [full]
    raise DocumentError(f"{path!r} does not exist under {_root}")


def sections(paths: Iterable[str]) -> list[Section]:
    """Every section of the documents at ``paths``."""
    found: list[Section] = []
    for path in paths:
        files = _files(path)
        if not files:
            raise DocumentError(f"{path!r} holds no Markdown document")
        for file in files:
            doc = file.relative_to(_root).as_posix()
            found += split(file.read_text(encoding="utf-8"), doc, _name(file))
    return found


def load() -> dict[str, list[Section]]:
    """At startup: read every declared document; a wrong one stops startup."""
    found: dict[str, list[Section]] = {}
    problems: list[str] = []
    for key, paths in declared().items():
        try:
            found[key] = sections(paths)
        except (DocumentError, OSError, UnicodeDecodeError) as exc:
            problems.append(f"{key!r}: {exc}")
    if problems:
        raise DocumentError("seat documents (CRADLE-DECISIONS.md #103): " + "; ".join(problems))
    return found


# ── Which seat knows what ───────────────────────────────────────────


def seat_keys(seat: Any) -> set[str]:
    """The ``KNOWLEDGE`` keys that name a seat: its kind and its template position."""
    keys = {seat["seat_kind"]} if seat["seat_kind"] else set()
    ref = seat["template_ref"]
    if ref and ":" in ref:
        template, position = ref.split(":", 1)
        keys |= {ref, f"{template.split('@', 1)[0]}:{position}"}
    return keys


def doc_names(path: str) -> list[str]:
    """The documents a declared path holds, as their sections name them."""
    return [file.relative_to(_root).as_posix() for file in _files(path)]
