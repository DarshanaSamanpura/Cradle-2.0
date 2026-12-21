"""Cradle patch-apply runtime.

This module is embedded verbatim into every generated
``cradle-patch-<from>-to-<to>.py`` script by ``cut_patch_release.py`` — it
lives here, as a normal importable/testable module, so the actual
merge/version-check logic is covered by this repo's own test suite.
``cut_patch_release.py`` reads this file's source text and stitches it
together with a per-patch embedded data block (``FROM_VERSION``,
``TO_VERSION``, ``FILES``) to produce the single, dependency-free file a
downstream project actually runs. See that script's module docstring for
the full mechanism and ``docs/guides/UPGRADING-CRADLE-PATCH.md`` for the
developer-facing walkthrough.

Deliberately stdlib-only (``subprocess``, ``base64``, ``pathlib``, ``re``)
— the generated script must run standalone in an arbitrary downstream
project with no access to this repo, no pip installs, and no shared git
history with Cradle. It only needs a local ``git`` binary (for
``git merge-file``) and Python 3.
"""

from __future__ import annotations

import base64
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

AGENT_MD = Path("AGENT.md")

_CRADLE_VERSION_RE = re.compile(r"^cradle_version:\s*(\S+)")


@dataclass(frozen=True)
class FileChange:
    """One file this patch touches. ``op`` is 'add', 'modify', or 'delete'.

    ``base``/``new`` are the file's raw bytes at the patch's from/to tags
    (``None`` for the side that doesn't apply — no ``base`` on an add, no
    ``new`` on a delete).
    """

    op: str
    base: bytes | None
    new: bytes | None


@dataclass
class ApplyResult:
    clean: list[str] = field(default_factory=list)
    conflicted: list[str] = field(default_factory=list)
    added: list[str] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)  # (path, reason)

    @property
    def ok(self) -> bool:
        return not self.conflicted


def read_cradle_version(project_root: Path) -> str | None:
    """The project's current ``cradle_version`` front-matter value, or
    ``None`` if ``AGENT.md`` is missing or has no such key.
    """
    agent_md = project_root / AGENT_MD
    if not agent_md.exists():
        return None
    for line in agent_md.read_text(encoding="utf-8").splitlines():
        m = _CRADLE_VERSION_RE.match(line.strip())
        if m:
            return m.group(1)
    return None


def write_cradle_version(project_root: Path, new_version: str) -> None:
    """Bump AGENT.md's ``cradle_version:`` in place, preserving any
    trailing ``# comment`` and every other line untouched.
    """
    agent_md = project_root / AGENT_MD
    lines = agent_md.read_text(encoding="utf-8").splitlines(keepends=True)
    for i, line in enumerate(lines):
        if _CRADLE_VERSION_RE.match(line.strip()):
            lines[i] = re.sub(r"^(\s*cradle_version:\s*)\S+", rf"\g<1>{new_version}", line)
            break
    agent_md.write_text("".join(lines), encoding="utf-8")


def _is_text(data: bytes) -> bool:
    try:
        data.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def _lf(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def _local_eol(current: bytes, data: bytes) -> bytes:
    """``data`` (LF, as git stores it) in the local file's line endings. A Windows
    checkout with ``core.autocrlf`` has CRLF on disk; writing LF back would turn
    every line of the file into a change."""
    return data.replace(b"\n", b"\r\n") if b"\r\n" in current else data


def apply_one_file(project_root: Path, rel_path: str, change: FileChange) -> tuple[str, str]:
    """Apply one file's change against the project's current tree.

    Returns ``(bucket, detail)`` where ``bucket`` is one of "clean",
    "conflicted", "added", "deleted", "skipped" (matching ``ApplyResult``'s
    field names) and ``detail`` is a short human-readable reason, mainly
    used for "skipped".
    """
    target = project_root / rel_path

    if change.op == "add":
        if target.exists():
            return "skipped", "Cradle added this file, but your project already has one at this path"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(change.new or b"")
        return "added", ""

    if change.op == "delete":
        if not target.exists():
            return "skipped", "already absent locally, nothing to delete"
        current = target.read_bytes()
        if _lf(current) != _lf(change.base or b""):
            return "skipped", "Cradle removed this file upstream, but your copy has local changes — left in place"
        target.unlink()
        return "deleted", ""

    # op == "modify"
    if not target.exists():
        return "skipped", "Cradle modified this file, but your project doesn't have it — add it by hand if needed"

    current = target.read_bytes()
    base, new = change.base or b"", change.new or b""
    if not (_is_text(current) and _is_text(base) and _is_text(new)):
        # Binary (or non-UTF-8 text): git merge-file can't 3-way merge it
        # sensibly. Only safe move is overwrite-if-unmodified, else skip.
        if current == new:
            return "clean", "already matches the patched version"
        if current == base:
            target.write_bytes(new)
            return "clean", "binary file, unmodified locally — overwritten with patched version"
        return "skipped", "binary file with local changes — can't 3-way merge, resolve by hand"

    # Text is compared and merged with LF line endings and written back in the
    # local file's own, so a CRLF checkout of an untouched file merges cleanly.
    if _lf(current) == _lf(new):
        return "clean", "already matches the patched version"
    return _merge_file(target, current, _lf(base), _lf(new))


def _merge_file(target: Path, current: bytes, base: bytes, new: bytes) -> tuple[str, str]:
    with tempfile.TemporaryDirectory() as tmp:
        ours_path = Path(tmp) / "yours"
        base_path = Path(tmp) / "base"
        new_path = Path(tmp) / "new"
        ours_path.write_bytes(_lf(current))
        base_path.write_bytes(base)
        new_path.write_bytes(new)
        result = subprocess.run(
            [
                "git",
                "merge-file",
                "--stdout",
                "-L",
                "yours",
                "-L",
                "cradle (before this patch)",
                "-L",
                "cradle (patched)",
                str(ours_path),
                str(base_path),
                str(new_path),
            ],
            capture_output=True,
        )
        target.write_bytes(_local_eol(current, result.stdout))
        if result.returncode == 0:
            return "clean", ""
        if result.returncode > 0:
            return "conflicted", f"{result.returncode} conflicting region(s) — resolve the <<<<<<< markers"
        return "conflicted", "git merge-file itself failed — resolve by hand"


def decode_files(raw: dict[str, dict[str, str | None]]) -> dict[str, FileChange]:
    """``FILES`` (as embedded in a generated script: base64 strings or
    ``None``) -> ``{path: FileChange}`` with real bytes.
    """
    decoded = {}
    for path, entry in raw.items():
        op = entry["op"]
        assert op is not None
        base_b64, new_b64 = entry.get("base"), entry.get("new")
        base = base64.b64decode(base_b64) if base_b64 else None
        new = base64.b64decode(new_b64) if new_b64 else None
        decoded[path] = FileChange(op=op, base=base, new=new)
    return decoded


def apply_patch(project_root: Path, files: dict[str, FileChange]) -> ApplyResult:
    result = ApplyResult()
    for rel_path, change in sorted(files.items()):
        bucket, detail = apply_one_file(project_root, rel_path, change)
        if bucket == "skipped":
            result.skipped.append((rel_path, detail))
        else:
            getattr(result, bucket).append(rel_path)
    return result


def report(result: ApplyResult, from_version: str, to_version: str) -> str:
    lines = [f"Applying Cradle patch {from_version} -> {to_version}:\n"]
    for path in result.clean:
        lines.append(f"  ✓ merged cleanly: {path}")
    for path in result.added:
        lines.append(f"  + added: {path}")
    for path in result.deleted:
        lines.append(f"  - removed: {path}")
    for path in result.conflicted:
        lines.append(f"  ✗ CONFLICT: {path}")
    for path, reason in result.skipped:
        lines.append(f"  ⚠ skipped: {path} ({reason})")
    lines.append("")
    if result.conflicted:
        lines.append(
            f"{len(result.conflicted)} file(s) have real conflicts — resolve the <<<<<<< markers "
            "before committing."
        )
    if result.skipped:
        lines.append(f"{len(result.skipped)} file(s) skipped — see reasons above, review by hand.")
    lines.append(
        f"\ncradle_version bumped to {to_version}. Nothing was staged or committed — "
        "review `git diff`, resolve anything flagged above, then commit."
    )
    return "\n".join(lines)


def _utf8_output() -> None:
    """The report uses ✓ and ✗; a Windows console defaults to cp1252 and would
    crash printing them. Self-contained on purpose — this file runs standalone."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None and (stream.encoding or "").lower() != "utf-8":
            reconfigure(encoding="utf-8", errors="replace")


def main(from_version: str, to_version: str, raw_files: dict[str, dict[str, str | None]]) -> int:
    _utf8_output()
    project_root = Path.cwd()
    current = read_cradle_version(project_root)
    if current != from_version:
        print(
            f"Refusing to apply: this patch is for cradle_version {from_version}, but "
            f"AGENT.md currently says {current!r}. Run it from the project this patch was "
            "generated for, or find the right patch for your version.",
            file=sys.stderr,
        )
        return 2

    files = decode_files(raw_files)
    result = apply_patch(project_root, files)
    write_cradle_version(project_root, to_version)
    print(report(result, from_version, to_version))
    return 1 if (result.conflicted or result.skipped) else 0
