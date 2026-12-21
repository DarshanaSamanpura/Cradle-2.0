"""`cradle-core-only` marker blocks in the template's pipeline and Makefile.

Luthen HQ's provisioning (`agent/provisioning/seed_repo.py` in the Luthen HQ
repo) cuts every block from a `# >>> cradle-core-only` line through the
matching `# <<< cradle-core-only` line out of `bitbucket-pipelines.yml` and
`Makefile` when it seeds a project repo. These tests apply the same rule to
this repo's real files and check what is left still works — the template must
keep the markers balanced and the stripped result valid.
"""

from __future__ import annotations

from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_START = "# >>> cradle-core-only"
_END = "# <<< cradle-core-only"


def _strip(text: str) -> tuple[str, int]:
    kept: list[str] = []
    in_block = False
    blocks = 0
    for line in text.splitlines(keepends=True):
        marker = line.strip()
        if marker == _START:
            assert not in_block, "nested start marker"
            in_block = True
        elif marker == _END:
            assert in_block, "end marker without a start"
            in_block = False
            blocks += 1
        elif not in_block:
            kept.append(line)
    assert not in_block, "start marker never closed"
    return "".join(kept), blocks


def _read(name: str) -> str:
    return (_ROOT / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("name", ["bitbucket-pipelines.yml", "Makefile"])
def test_markers_are_balanced_and_present(name: str) -> None:
    _stripped, blocks = _strip(_read(name))
    assert blocks >= 1  # provisioning warns and strips nothing for a file with none


_SYNC = "Report delivery status to Luthen HQ"
_GATE = "Gate — lint, types, security, tests, audit"
_ANNOUNCE = "Announce Cradle Core release to Luthen HQ"


def _stages(entries: list[dict]) -> list[list[dict]]:
    """A pipeline as its stages, in order: each a list of the steps run together
    (one for a plain step, several for a ``parallel`` block)."""
    return [[p["step"] for p in e["parallel"]] if "parallel" in e else [e["step"]]
            for e in entries]


def _names(stage: list[dict]) -> set[str]:
    return {step["name"] for step in stage}


def test_stripped_pipeline_has_no_announce_step_and_keeps_dt_sync_on_default_and_main() -> None:
    stripped, blocks = _strip(_read("bitbucket-pipelines.yml"))
    assert blocks == 2  # header variables + the announce step
    assert "announce_to_hq" not in stripped
    assert "Announce Cradle Core" not in stripped
    assert "CRADLE_CORE_HQ_KEY" not in stripped

    yaml = pytest.importorskip("yaml")
    doc = yaml.safe_load(stripped)
    default_stages = _stages(doc["pipelines"]["default"])
    main_stages = _stages(doc["pipelines"]["branches"]["main"])
    # The HQ sync runs beside the gate, so it reports even when the gate fails.
    assert [_names(s) for s in default_stages] == [{_GATE, _SYNC}]
    assert [_names(s) for s in main_stages] == [{_GATE, _SYNC}]
    sync = next(step for step in default_stages[0] if step["name"] == _SYNC)
    assert sync["script"] == ["python backend/scripts/hq_report.py --strict"]


def test_the_unstripped_pipeline_still_announces_on_main_after_the_gate() -> None:
    yaml = pytest.importorskip("yaml")
    doc = yaml.safe_load(_read("bitbucket-pipelines.yml"))
    stages = _stages(doc["pipelines"]["branches"]["main"])
    assert [_names(s) for s in stages] == [{_GATE, _SYNC}, {_ANNOUNCE}]


def test_every_pull_request_is_gated() -> None:
    yaml = pytest.importorskip("yaml")
    doc = yaml.safe_load(_read("bitbucket-pipelines.yml"))
    stages = _stages(doc["pipelines"]["pull-requests"]["**"])
    assert [_names(s) for s in stages] == [{_GATE}]
    gate = stages[0][0]
    assert "docker" in gate["services"]
    script = "\n".join(gate["script"])
    for command in ("ruff check", "mypy agent scripts", "bandit", "audit_agent_md.py",
                    "audit_decisions.py", "npx tsc -b", "npx eslint", "npx vitest run",
                    "-m pytest", "audit_hardening.py", "TESTCONTAINERS_RYUK_DISABLED=true"):
        assert command in script, command


def test_stripped_makefile_drops_cut_patch_but_keeps_hq_targets() -> None:
    stripped, blocks = _strip(_read("Makefile"))
    assert blocks == 1
    assert "cut_patch_release" not in stripped
    assert "\ncut-patch:" not in stripped
    for target in ("hq-sync:", "hq-update:", "cr-pull:"):
        assert f"\n{target}" in stripped
