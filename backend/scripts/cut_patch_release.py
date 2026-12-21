"""Generate a single, self-contained Cradle patch-apply script.

A downstream project on Cradle `v1.1.1` has no `git remote`/shared history
back to this repo (see docs/guides/RELEASING-CRADLE.md) — the existing
`docs/guides/UPGRADING-CRADLE.md` path handles major/minor jumps via deliberate, prose-driven reconciliation with Claude
Code. For a *patch* bump (`v1.1.1` -> `v1.1.2`, same major.minor), that
much ceremony is overkill: a patch is, by definition, scoped to
Cradle-owned infrastructure files a project almost never hand-edits.

This script generates the mechanical alternative: one plain-Python file
(`cradle-patch-v1.1.1-to-v1.1.2.py`), with every changed file's before/
after content embedded as base64 directly in its own source, that a
downstream dev runs from their project root with nothing else — no
network access, no Cradle checkout, no shared git history required. It
3-way-merges each embedded file (via `patch_runtime.py`'s logic, stitched
into the output verbatim) against whatever the project currently has:
clean where untouched, real `<<<<<<<` conflict markers only where the dev
has genuinely customized that exact region. See
`docs/guides/UPGRADING-CRADLE-PATCH.md` for the developer-facing walkthrough.

Run with ``make cut-patch FROM=v1.1.1 TO=v1.1.2`` or directly:

    python backend/scripts/cut_patch_release.py v1.1.1 v1.1.2 [output_path]

Refuses (exit 1) if the diff between the two tags touches any
project-owned path (AGENT.md, docs/decisions/DECISIONS.md,
DEVELOPMENT_PLAN.md, docs/plans/, backend/.env, backend/app.db) — those
are never eligible for a patch by definition, except AGENT.md's
``cradle_version:`` stamp, which every release bumps and the generated
script writes itself; a maintainer who genuinely
needs to touch one of those between two tags has cut something bigger
than a patch and should use the existing minor/major upgrade path instead.
"""

from __future__ import annotations

import ast
import base64
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
ROOT = BACKEND.parent

RUNTIME_MODULE = HERE / "patch_runtime.py"

# Paths that must never appear in a patch's diff — always project-owned
# the moment a project is instantiated, never Cradle's to overwrite.
# Prefix-matched: an entry ending in "/" matches anything under it.
PROJECT_OWNED_PATHS = (
    "AGENT.md",
    "docs/decisions/DECISIONS.md",
    "DEVELOPMENT_PLAN.md",
    "docs/plans/",
    "backend/.env",
    "backend/app.db",
)


class PatchScopeError(Exception):
    """Raised when a tag pair's diff touches a project-owned path."""


def _is_project_owned(path: str) -> bool:
    return any(path == p or (p.endswith("/") and path.startswith(p)) for p in PROJECT_OWNED_PATHS)


def changed_paths(from_tag: str, to_tag: str) -> list[tuple[str, str]]:
    """``[(status, path)]`` between two tags — "A"/"M"/"D", no rename detection.

    Renames are deliberately treated as delete+add (``--no-renames``): a
    patch renaming a file is arguably a bigger change than a patch should
    be making, and delete+add degrades safely (see patch_runtime.py's
    conservative "only delete if unmodified" / "only add if absent"
    handling) rather than needing dedicated rename-tracking logic.
    """
    result = subprocess.run(
        ["git", "diff", "--name-status", "--no-renames", f"{from_tag}..{to_tag}"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    changes = []
    for line in result.stdout.splitlines():
        status, path = line.split("\t", 1)
        changes.append((status[0], path))  # first char: A/M/D (ignore score suffix)
    return changes


def _without_stamp(content: bytes | None) -> list[str]:
    lines = (content or b"").decode("utf-8", errors="replace").splitlines()
    return [line for line in lines if not line.lstrip().startswith("cradle_version:")]


def drop_version_stamp(
    from_tag: str, to_tag: str, changes: list[tuple[str, str]]
) -> list[tuple[str, str]]:
    """``changes`` without AGENT.md when only its ``cradle_version:`` line moved.

    Every release bumps that stamp (docs/guides/RELEASING-CRADLE.md step 3),
    and the generated script writes the project's own stamp itself
    (patch_runtime.write_cradle_version) — so a stamp-only change is not a
    project-owned edit, and AGENT.md is never shipped. Any other line changed
    in AGENT.md still refuses the patch in check_scope.
    """
    stamp_only = ("M", "AGENT.md") in changes and _without_stamp(
        _show(from_tag, "AGENT.md")
    ) == _without_stamp(_show(to_tag, "AGENT.md"))
    return [c for c in changes if not (stamp_only and c == ("M", "AGENT.md"))]


def check_scope(changes: list[tuple[str, str]]) -> None:
    violations = [path for _status, path in changes if _is_project_owned(path)]
    if violations:
        raise PatchScopeError(
            "This tag pair's diff touches project-owned path(s), so it can't ship as a "
            "patch:\n" + "\n".join(f"  - {p}" for p in violations) + "\n\n"
            "Either this isn't actually a patch-scoped change (use the normal minor/major "
            "release process), or one of these paths was touched by accident."
        )


def _show(tag: str, path: str) -> bytes | None:
    """``git show <tag>:<path>`` content, or None if the path doesn't exist at that tag."""
    result = subprocess.run(
        ["git", "show", f"{tag}:{path}"], cwd=ROOT, capture_output=True, check=False
    )
    if result.returncode != 0:
        return None
    return result.stdout


def build_files_payload(from_tag: str, to_tag: str, changes: list[tuple[str, str]]) -> dict:
    files: dict[str, dict[str, str | None]] = {}
    for status, path in changes:
        base = _show(from_tag, path)
        new = _show(to_tag, path)
        op = {"A": "add", "D": "delete", "M": "modify"}.get(status, "modify")
        files[path] = {
            "op": op,
            "base": base64.b64encode(base).decode("ascii") if base is not None else None,
            "new": base64.b64encode(new).decode("ascii") if new is not None else None,
        }
    return files


def _strip_module_docstring(source: str) -> str:
    """Drop ``source``'s leading module docstring statement, if any.

    The generated file supplies its own top-level docstring (below); a
    *second* bare string-literal statement right after it — even though
    it's semantically a no-op — makes Python reject the runtime module's
    own ``from __future__ import annotations`` a few lines later
    ("must occur at the beginning of the file"). Locating the docstring
    via ``ast`` (rather than string-matching triple-quotes) is robust to
    however the docstring happens to be formatted.
    """
    tree = ast.parse(source)
    if not tree.body or not isinstance(tree.body[0], ast.Expr):
        return source
    first_value = tree.body[0].value
    if not (isinstance(first_value, ast.Constant) and isinstance(first_value.value, str)):
        return source
    lines = source.splitlines(keepends=True)
    return "".join(lines[tree.body[0].end_lineno :])


def render_script(from_tag: str, to_tag: str, files: dict) -> str:
    runtime_source = _strip_module_docstring(RUNTIME_MODULE.read_text(encoding="utf-8"))
    return (
        f'"""Cradle patch {from_tag} -> {to_tag}. Auto-generated by '
        f'cut_patch_release.py — do not hand-edit.\n\n'
        f'Run from your project root: python {_output_name(from_tag, to_tag)}\n'
        f'See docs/guides/UPGRADING-CRADLE-PATCH.md for what this does and how to read '
        f'its output.\n"""\n\n'
        f"{runtime_source}\n\n"
        f"FROM_VERSION = {from_tag!r}\n"
        f"TO_VERSION = {to_tag!r}\n"
        f"FILES = {files!r}\n\n"
        f'if __name__ == "__main__":\n'
        f"    sys.exit(main(FROM_VERSION, TO_VERSION, FILES))\n"
    )


def _output_name(from_tag: str, to_tag: str) -> str:
    return f"cradle-patch-{from_tag}-to-{to_tag}.py"


def generate(from_tag: str, to_tag: str, output_path: Path | None = None) -> Path:
    changes = changed_paths(from_tag, to_tag)
    if not changes:
        raise PatchScopeError(f"No differences found between {from_tag} and {to_tag}.")
    changes = drop_version_stamp(from_tag, to_tag, changes)
    check_scope(changes)
    files = build_files_payload(from_tag, to_tag, changes)
    script = render_script(from_tag, to_tag, files)
    out = output_path or (ROOT / _output_name(from_tag, to_tag))
    out.write_text(script, encoding="utf-8")
    return out


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("Usage: cut_patch_release.py FROM_TAG TO_TAG [output_path]", file=sys.stderr)
        return 1
    from_tag, to_tag = argv[0], argv[1]
    output_path = Path(argv[2]) if len(argv) > 2 else None
    try:
        out = generate(from_tag, to_tag, output_path)
    except (PatchScopeError, subprocess.CalledProcessError) as e:
        print(f"Failed to generate patch: {e}", file=sys.stderr)
        return 1
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
