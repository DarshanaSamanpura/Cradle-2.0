#!/usr/bin/env python3
"""Announce this repo's own Cradle Core release to Luthen HQ.

    THIS SCRIPT ONLY MAKES SENSE IN THE REAL CRADLE CORE REPO.
    Luthen HQ's provisioning strips it (and the pipeline step that runs it)
    from new project repos, but a hand-cloned fork can still inherit it. It
    refuses to run anywhere except `aldi-workspace/cradle` (checked against
    Bitbucket's BITBUCKET_REPO_FULL_NAME), so a workspace-level
    CRADLE_CORE_HQ_KEY_* variable can never make a project announce its own
    cradle_version as the new "latest". See docs/CRADLE-CORE-CONTRACT.md in the
    Luthen HQ repo for the wire contract this implements.

Usage
-----
    python announce_to_hq.py              # read cradle_version, announce it
    python announce_to_hq.py --dry-run    # print what would be sent, send nothing
    python announce_to_hq.py --notes "..."  # optional changelog line

Configuration — three variables, from the environment or a local .env:

    LUTHEN_HQ_URL             e.g. https://hq.luthen.ai (shared with hq_report.py)
    CRADLE_CORE_HQ_KEY_ID     the system key's key_id half (12 hex chars)
    CRADLE_CORE_HQ_KEY_SECRET the system key's secret half — never logged, never sent

**Unset credentials are a clean skip, not an error** — this is what makes it
safe for the identical bitbucket-pipelines.yml to be copied into every fork
Branch D provisions (docs/CRADLE-CORE-CONTRACT.md is unambiguous that only
the real Cradle Core repo ever holds a `cradle_core`-scoped system key).
A configured-but-failing call (bad signature, HQ down, wrong version) is
the opposite: a real defect in a release that's actually shipping, so it
exits non-zero unconditionally — there is no `--strict` flag here the way
hq_report.py has one, because this script has exactly one caller (the
merge-to-main pipeline step) and no "every commit, everywhere" use case
that would need a lenient default.

Where the version comes from
-----------------------------
`cradle_version:` in this repo's own AGENT.md front-matter — not a
committed VERSION file. docs/guides/RELEASING-CRADLE.md's release-cutting
checklist bumps this field on every release; docs/DT-ONBOARDING.md's Step 7
and Branch D's seed_repo.py (Luthen HQ repo) both already read it as the
authoritative source for a project's starting Cradle Core version. This
script is a third, independent reader of the same field — see
docs/CRADLE-CORE-CONTRACT.md's own note (added alongside this script) for
why that doc's earlier "a version file committed in the repo" language was
corrected to match.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

TIMEOUT_SECONDS = 10
AGENT_MD_FILE = "AGENT.md"
# The one repo allowed to announce. Compared case-insensitively.
UPSTREAM_REPO_FULL_NAME = "aldi-workspace/cradle"

_CRADLE_VERSION_RE = re.compile(r"^cradle_version:\s*v?(\d+\.\d+\.\d+)", re.MULTILINE)


class AnnounceError(Exception):
    """A configured call to Luthen HQ failed — a real defect, not a skip."""


# ── Config (same minimal .env loader as hq_report.py — kept local rather
#    than imported, so the two scripts stay independently copy-able) ──────


def load_env(root: Path) -> None:
    """Merge a local .env into os.environ without overriding real env vars."""
    for candidate in (root / ".env", root / "backend" / ".env"):
        if not candidate.is_file():
            continue
        for raw in candidate.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


def repo_root(start: Path | None = None) -> Path:
    """Git top level, falling back to the script's parent tree."""
    start = start or Path.cwd()
    import subprocess

    try:
        out = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=str(start), capture_output=True, timeout=10,
            encoding="utf-8", errors="replace",
        )
        if out.returncode == 0 and out.stdout and out.stdout.strip():
            return Path(out.stdout.strip())
    except Exception:
        pass
    return start


# ── Version resolution ─────────────────────────────────────────────


def read_cradle_version(root: Path) -> str:
    """Read `cradle_version:` from this repo's own AGENT.md front-matter.

    Raises AnnounceError if AGENT.md is missing or the field isn't there —
    both are real problems for the one repo this script is meant to run in.
    """
    agent_md = root / AGENT_MD_FILE
    if not agent_md.is_file():
        raise AnnounceError(f"no {AGENT_MD_FILE} at repo root — cannot resolve cradle_version")
    text = agent_md.read_text(encoding="utf-8", errors="replace")
    match = _CRADLE_VERSION_RE.search(text)
    if not match:
        raise AnnounceError(f"{AGENT_MD_FILE} has no cradle_version front-matter field")
    return match.group(1)


# ── Transport — CRADLE-CORE-CONTRACT.md §3's reference implementation ──


def announce(hq_url: str, key_id: str, secret: str, version: str, notes: str | None = None) -> dict:
    """POST the HMAC-signed version announcement. Raises AnnounceError on any failure.

    Signature: hex(HMAC-SHA256(secret, f"{timestamp}." + raw_body_bytes)) — signed
    over the exact bytes sent, before any later serialization drift could change them.
    """
    body = json.dumps({"version": version, "notes": notes}).encode("utf-8")
    timestamp = str(int(time.time()))
    signature = hmac.new(
        secret.encode("utf-8"), timestamp.encode("utf-8") + b"." + body, hashlib.sha256
    ).hexdigest()
    req = urllib.request.Request(
        hq_url.rstrip("/") + "/api/cradle-core/version",
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {key_id}",
            "X-HQ-Timestamp": timestamp,
            "X-HQ-Signature": signature,
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise AnnounceError(f"HQ rejected the announce ({exc.code}): {detail}") from exc
    except Exception as exc:
        raise AnnounceError(f"could not reach Luthen HQ: {exc}") from exc


# ── CLI ─────────────────────────────────────────────────────────────


def _make_output_utf8_safe() -> None:
    """Same fix as hq_report.py's helper of the same name — Windows consoles
    default to cp1252, which raises on the em-dashes this script prints."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    _make_output_utf8_safe()
    parser = argparse.ArgumentParser(description="Announce this repo's Cradle Core release to Luthen HQ.")
    parser.add_argument("--notes", default=None, help="optional one-line changelog note")
    parser.add_argument("--dry-run", action="store_true", help="print what would be sent, send nothing")
    args = parser.parse_args(argv)

    # Bitbucket Pipelines sets this on every run; unset means a local run, which
    # keeps the pre-guard behaviour (--dry-run and manual announces still work).
    repo_full_name = os.environ.get("BITBUCKET_REPO_FULL_NAME", "").strip()
    if repo_full_name and repo_full_name.lower() != UPSTREAM_REPO_FULL_NAME:
        print("announce_to_hq: skipping announce: not the cradle-core repo")
        return 0

    root = repo_root()
    load_env(root)

    try:
        version = read_cradle_version(root)
    except AnnounceError as exc:
        print(f"announce_to_hq: {exc}", file=sys.stderr)
        return 1

    if args.dry_run:
        print(json.dumps({"version": version, "notes": args.notes}, indent=2))
        return 0

    hq_url = os.environ.get("LUTHEN_HQ_URL", "").strip()
    key_id = os.environ.get("CRADLE_CORE_HQ_KEY_ID", "").strip()
    secret = os.environ.get("CRADLE_CORE_HQ_KEY_SECRET", "").strip()

    # Unset credentials are expected on every fork of this repo — a clean
    # skip, not an error. See the module docstring for why this differs
    # from the exit-1-unconditionally path below.
    if not hq_url or not key_id or not secret:
        print(
            "announce_to_hq: LUTHEN_HQ_URL/CRADLE_CORE_HQ_KEY_ID/"
            "CRADLE_CORE_HQ_KEY_SECRET not set — skipping announce"
        )
        return 0

    try:
        result = announce(hq_url, key_id, secret, version, notes=args.notes)
    except AnnounceError as exc:
        print(f"announce_to_hq: {exc}", file=sys.stderr)
        return 1

    if result.get("created"):
        print(f"announce_to_hq: announced Cradle Core v{version}")
    else:
        print(f"announce_to_hq: v{version} was already announced — no-op")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
