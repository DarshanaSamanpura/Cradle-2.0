"""`announce_to_hq.py` repo-name guard.

The script only makes sense in the real Cradle Core repo. Luthen HQ strips it
from provisioned repos, but a hand-cloned fork can still inherit it, and a
workspace-level CRADLE_CORE_HQ_KEY_* variable would then make that fork
announce its own `cradle_version` as the new "latest". The guard compares
Bitbucket's BITBUCKET_REPO_FULL_NAME with `aldi-workspace/cradle`.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "announce_to_hq.py"


def _load():
    spec = importlib.util.spec_from_file_location("announce_to_hq", _SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


announce = _load()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    (tmp_path / "AGENT.md").write_text("---\ncradle_version: v1.9.1\n---\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    for var in ("LUTHEN_HQ_URL", "CRADLE_CORE_HQ_KEY_ID", "CRADLE_CORE_HQ_KEY_SECRET", "BITBUCKET_REPO_FULL_NAME"):
        monkeypatch.delenv(var, raising=False)

    def explode(*a, **k):
        raise AssertionError("no network call expected")

    monkeypatch.setattr(announce.urllib.request, "urlopen", explode)
    return tmp_path


def _configure_credentials(monkeypatch) -> None:
    monkeypatch.setenv("LUTHEN_HQ_URL", "https://hq.example.com")
    monkeypatch.setenv("CRADLE_CORE_HQ_KEY_ID", "abcdef123456")
    monkeypatch.setenv("CRADLE_CORE_HQ_KEY_SECRET", "s3cret")


def test_upstream_repo_name_is_the_real_cradle_repo() -> None:
    assert announce.UPSTREAM_REPO_FULL_NAME == "aldi-workspace/cradle"


@pytest.mark.parametrize("name", ["acme/acme-portal", "aldi-workspace/acme-portal", "someone/cradle"])
def test_any_other_repo_skips_even_with_credentials_configured(repo, monkeypatch, capsys, name) -> None:
    _configure_credentials(monkeypatch)
    monkeypatch.setenv("BITBUCKET_REPO_FULL_NAME", name)
    assert announce.main([]) == 0
    assert "skipping announce: not the cradle-core repo" in capsys.readouterr().out


@pytest.mark.parametrize("name", ["aldi-workspace/cradle", "Aldi-Workspace/Cradle", " ALDI-WORKSPACE/CRADLE "])
def test_the_upstream_repo_is_compared_case_insensitively_and_proceeds(repo, monkeypatch, capsys, name) -> None:
    monkeypatch.setenv("BITBUCKET_REPO_FULL_NAME", name)
    assert announce.main(["--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out)["version"] == "1.9.1"


def test_a_local_run_without_the_variable_keeps_working(repo, capsys) -> None:
    assert announce.main(["--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out)["version"] == "1.9.1"


def test_a_local_run_without_credentials_is_still_a_clean_skip(repo, capsys) -> None:
    assert announce.main([]) == 0
    assert "not set — skipping announce" in capsys.readouterr().out
