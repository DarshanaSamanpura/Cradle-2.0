"""Tests for backend/scripts/patch_runtime.py.

This module gets embedded verbatim into every generated Cradle patch
script (see cut_patch_release.py) and runs standalone in an arbitrary
downstream project with no access to this repo — it only needs a local
`git` binary. `git merge-file`'s actual conflict semantics matter here
(adjacent-but-different-line changes DO conflict, same as a normal `git
merge` — not a bug, just how diff3 hunking works), so these tests exercise
the real `git merge-file` subprocess, not a mock.
"""

from __future__ import annotations

import base64
import subprocess

from scripts import patch_runtime as pr

# ── read/write cradle_version ──────────────────────────────────────────


def _agent_md(tmp_path, content: str):
    path = tmp_path / "AGENT.md"
    path.write_text(content, encoding="utf-8")
    return path


def test_read_cradle_version_finds_value_with_trailing_comment(tmp_path) -> None:
    _agent_md(
        tmp_path,
        "---\nagent_name: Foo\ncradle_version: v1.8.0             # don't hand-edit.\n---\n",
    )
    assert pr.read_cradle_version(tmp_path) == "v1.8.0"


def test_read_cradle_version_none_when_missing_file(tmp_path) -> None:
    assert pr.read_cradle_version(tmp_path) is None


def test_read_cradle_version_none_when_no_key(tmp_path) -> None:
    _agent_md(tmp_path, "---\nagent_name: Foo\n---\n")
    assert pr.read_cradle_version(tmp_path) is None


def test_write_cradle_version_bumps_in_place_preserving_comment(tmp_path) -> None:
    _agent_md(
        tmp_path,
        "---\nagent_name: Foo\ncradle_version: v1.8.0             # don't hand-edit.\nlast_updated: TBD\n---\n",
    )
    pr.write_cradle_version(tmp_path, "v1.8.1")
    content = (tmp_path / "AGENT.md").read_text(encoding="utf-8")
    assert "cradle_version: v1.8.1             # don't hand-edit." in content
    assert "agent_name: Foo" in content
    assert "last_updated: TBD" in content


# ── apply_one_file: add / delete / modify(text) / modify(binary) ───────


def test_apply_one_file_add_writes_new_file(tmp_path) -> None:
    change = pr.FileChange(op="add", base=None, new=b"hello\n")
    bucket, _ = pr.apply_one_file(tmp_path, "docs/protocols/NEW.md", change)
    assert bucket == "added"
    assert (tmp_path / "docs/protocols/NEW.md").read_bytes() == b"hello\n"


def test_apply_one_file_add_skips_when_path_already_exists(tmp_path) -> None:
    existing = tmp_path / "NEW.md"
    existing.write_bytes(b"dev's own file\n")
    change = pr.FileChange(op="add", base=None, new=b"cradle version\n")
    bucket, reason = pr.apply_one_file(tmp_path, "NEW.md", change)
    assert bucket == "skipped"
    assert "already has one" in reason
    assert existing.read_bytes() == b"dev's own file\n"  # untouched


def test_apply_one_file_delete_removes_unmodified_file(tmp_path) -> None:
    target = tmp_path / "OLD.md"
    target.write_bytes(b"old content\n")
    change = pr.FileChange(op="delete", base=b"old content\n", new=None)
    bucket, _ = pr.apply_one_file(tmp_path, "OLD.md", change)
    assert bucket == "deleted"
    assert not target.exists()


def test_apply_one_file_delete_skips_when_locally_modified(tmp_path) -> None:
    target = tmp_path / "OLD.md"
    target.write_bytes(b"dev extended this\n")
    change = pr.FileChange(op="delete", base=b"old content\n", new=None)
    bucket, reason = pr.apply_one_file(tmp_path, "OLD.md", change)
    assert bucket == "skipped"
    assert "local changes" in reason
    assert target.exists()  # not deleted


def test_apply_one_file_delete_skips_when_already_absent(tmp_path) -> None:
    change = pr.FileChange(op="delete", base=b"old content\n", new=None)
    bucket, reason = pr.apply_one_file(tmp_path, "OLD.md", change)
    assert bucket == "skipped"
    assert "already absent" in reason


def test_apply_one_file_modify_skips_when_target_missing(tmp_path) -> None:
    change = pr.FileChange(op="modify", base=b"a\n", new=b"b\n")
    bucket, reason = pr.apply_one_file(tmp_path, "missing.md", change)
    assert bucket == "skipped"
    assert "doesn't have it" in reason


def test_apply_one_file_modify_noop_when_already_matches_new(tmp_path) -> None:
    target = tmp_path / "F.md"
    target.write_bytes(b"already patched\n")
    change = pr.FileChange(op="modify", base=b"old\n", new=b"already patched\n")
    bucket, _ = pr.apply_one_file(tmp_path, "F.md", change)
    assert bucket == "clean"


def test_apply_one_file_modify_clean_merge_non_adjacent_changes(tmp_path) -> None:
    target = tmp_path / "F.md"
    target.write_bytes(b"L1-LOCAL\nL2\nL3\nL4\nL5\nL6\nL7\nL8\n")
    base = b"L1\nL2\nL3\nL4\nL5\nL6\nL7\nL8\n"
    new = b"L1\nL2\nL3\nL4-UPSTREAM\nL5\nL6\nL7\nL8\n"
    change = pr.FileChange(op="modify", base=base, new=new)
    bucket, _ = pr.apply_one_file(tmp_path, "F.md", change)
    assert bucket == "clean"
    result = target.read_bytes()
    assert b"L1-LOCAL" in result
    assert b"L4-UPSTREAM" in result


def test_apply_one_file_modify_conflicts_on_overlapping_changes(tmp_path) -> None:
    target = tmp_path / "F.md"
    target.write_bytes(b"L1\nL2-LOCAL\nL3\n")
    base = b"L1\nL2\nL3\n"
    new = b"L1\nL2-UPSTREAM\nL3\n"
    change = pr.FileChange(op="modify", base=base, new=new)
    bucket, reason = pr.apply_one_file(tmp_path, "F.md", change)
    assert bucket == "conflicted"
    assert "conflicting region" in reason
    result = target.read_bytes()
    assert b"<<<<<<<" in result
    assert b"L2-LOCAL" in result
    assert b"L2-UPSTREAM" in result


def test_apply_one_file_modify_binary_overwrites_when_unmodified(tmp_path) -> None:
    target = tmp_path / "icon.png"
    base = b"\x89PNG\x00\x01OLD"
    new = b"\x89PNG\x00\x01NEW"
    target.write_bytes(base)
    change = pr.FileChange(op="modify", base=base, new=new)
    bucket, reason = pr.apply_one_file(tmp_path, "icon.png", change)
    assert bucket == "clean"
    assert "binary" in reason
    assert target.read_bytes() == new


def test_apply_one_file_modify_binary_skips_when_locally_modified(tmp_path) -> None:
    target = tmp_path / "icon.png"
    base = b"\x89PNG\x00\x01OLD"
    new = b"\x89PNG\x00\x01NEW"
    local = b"\x89PNG\x00\x01DEVS-OWN-ICON"
    target.write_bytes(local)
    change = pr.FileChange(op="modify", base=base, new=new)
    bucket, reason = pr.apply_one_file(tmp_path, "icon.png", change)
    assert bucket == "skipped"
    assert "can't 3-way merge" in reason
    assert target.read_bytes() == local  # untouched


# ── decode_files / apply_patch / report ─────────────────────────────────


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def test_decode_files_round_trips_base64() -> None:
    raw: dict[str, dict[str, str | None]] = {
        "a.md": {"op": "modify", "base": _b64(b"old"), "new": _b64(b"new")},
        "b.md": {"op": "add", "base": None, "new": _b64(b"fresh")},
    }
    decoded = pr.decode_files(raw)
    assert decoded["a.md"] == pr.FileChange(op="modify", base=b"old", new=b"new")
    assert decoded["b.md"] == pr.FileChange(op="add", base=None, new=b"fresh")


def test_apply_patch_aggregates_results_by_bucket(tmp_path) -> None:
    (tmp_path / "modme.md").write_bytes(b"old\n")
    files = {
        "modme.md": pr.FileChange(op="modify", base=b"old\n", new=b"new\n"),
        "addme.md": pr.FileChange(op="add", base=None, new=b"x\n"),
    }
    result = pr.apply_patch(tmp_path, files)
    assert result.clean == ["modme.md"]
    assert result.added == ["addme.md"]
    assert result.ok is True


def test_apply_patch_ok_is_false_when_anything_conflicts(tmp_path) -> None:
    (tmp_path / "f.md").write_bytes(b"L1\nL2-LOCAL\nL3\n")
    files = {"f.md": pr.FileChange(op="modify", base=b"L1\nL2\nL3\n", new=b"L1\nL2-UP\nL3\n")}
    result = pr.apply_patch(tmp_path, files)
    assert result.ok is False
    assert result.conflicted == ["f.md"]


def test_report_mentions_every_bucket_and_the_new_version() -> None:
    result = pr.ApplyResult(
        clean=["a.md"],
        conflicted=["b.md"],
        added=["c.md"],
        deleted=["d.md"],
        skipped=[("e.md", "some reason")],
    )
    text = pr.report(result, "v1.1.1", "v1.1.2")
    assert "a.md" in text and "merged cleanly" in text
    assert "CONFLICT" in text and "b.md" in text
    assert "added: c.md" in text
    assert "removed: d.md" in text
    assert "e.md" in text and "some reason" in text
    assert "v1.1.2" in text
    assert "1 file(s) have real conflicts" in text


# ── main(): version guard + end-to-end exit codes ──────────────────────


def test_main_refuses_when_cradle_version_does_not_match(tmp_path, monkeypatch, capsys) -> None:
    _agent_md(tmp_path, "---\ncradle_version: v1.1.1\n---\n")
    monkeypatch.chdir(tmp_path)
    rc = pr.main("v1.2.0", "v1.2.1", {})
    assert rc == 2
    assert "Refusing to apply" in capsys.readouterr().err


def test_main_applies_cleanly_and_bumps_version(tmp_path, monkeypatch, capsys) -> None:
    _agent_md(tmp_path, "---\ncradle_version: v1.1.1\n---\n")
    (tmp_path / "note.md").write_text("old\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    raw_files: dict[str, dict[str, str | None]] = {
        "note.md": {"op": "modify", "base": _b64(b"old\n"), "new": _b64(b"new\n")}
    }
    rc = pr.main("v1.1.1", "v1.1.2", raw_files)

    assert rc == 0
    assert (tmp_path / "note.md").read_text(encoding="utf-8") == "new\n"
    assert pr.read_cradle_version(tmp_path) == "v1.1.2"
    assert "v1.1.1 -> v1.1.2" in capsys.readouterr().out


def test_main_returns_1_when_a_conflict_occurs_but_still_bumps_version(
    tmp_path, monkeypatch
) -> None:
    _agent_md(tmp_path, "---\ncradle_version: v1.1.1\n---\n")
    (tmp_path / "note.md").write_text("L1\nL2-LOCAL\nL3\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    raw_files: dict[str, dict[str, str | None]] = {
        "note.md": {
            "op": "modify",
            "base": _b64(b"L1\nL2\nL3\n"),
            "new": _b64(b"L1\nL2-UP\nL3\n"),
        }
    }
    rc = pr.main("v1.1.1", "v1.1.2", raw_files)

    assert rc == 1
    assert pr.read_cradle_version(tmp_path) == "v1.1.2"  # bumped even with a conflict pending
    assert b"<<<<<<<" in (tmp_path / "note.md").read_bytes()


def test_git_merge_file_binary_is_available() -> None:
    # Sanity check the environment actually has a usable `git merge-file` —
    # every real test above depends on it silently; this makes a missing
    # binary fail with a clear message instead of a wall of confusing
    # downstream failures.
    result = subprocess.run(["git", "merge-file", "--help"], capture_output=True)
    assert result.returncode == 0


# ── Windows checkouts: CRLF on disk, LF in the patch ───────────────────


def test_an_untouched_crlf_file_merges_cleanly_and_keeps_crlf(tmp_path) -> None:
    (tmp_path / "f.md").write_bytes(b"L1\r\nL2\r\nL3\r\n")
    change = pr.FileChange(op="modify", base=b"L1\nL2\nL3\n", new=b"L1\nL2-UP\nL3\n")
    bucket, _ = pr.apply_one_file(tmp_path, "f.md", change)
    assert bucket == "clean"
    assert (tmp_path / "f.md").read_bytes() == b"L1\r\nL2-UP\r\nL3\r\n"


def test_a_crlf_file_already_patched_is_recognised(tmp_path) -> None:
    (tmp_path / "f.md").write_bytes(b"new\r\n")
    change = pr.FileChange(op="modify", base=b"old\n", new=b"new\n")
    assert pr.apply_one_file(tmp_path, "f.md", change) == (
        "clean", "already matches the patched version")


def test_a_real_local_change_in_a_crlf_file_still_conflicts(tmp_path) -> None:
    (tmp_path / "f.md").write_bytes(b"L1\r\nL2-LOCAL\r\nL3\r\n")
    change = pr.FileChange(op="modify", base=b"L1\nL2\nL3\n", new=b"L1\nL2-UP\nL3\n")
    bucket, _ = pr.apply_one_file(tmp_path, "f.md", change)
    merged = (tmp_path / "f.md").read_bytes()
    assert bucket == "conflicted"
    assert b"<<<<<<< yours\r\nL2-LOCAL\r\n" in merged


def test_an_untouched_crlf_file_is_deleted_when_cradle_removes_it(tmp_path) -> None:
    (tmp_path / "gone.md").write_bytes(b"x\r\ny\r\n")
    change = pr.FileChange(op="delete", base=b"x\ny\n", new=None)
    assert pr.apply_one_file(tmp_path, "gone.md", change)[0] == "deleted"
    assert not (tmp_path / "gone.md").exists()


def test_the_report_prints_on_a_cp1252_console(monkeypatch) -> None:
    import io

    stream = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(pr.sys, "stdout", stream)
    pr._utf8_output()
    print("✓ merged, ✗ conflict", file=stream)
    stream.flush()
    assert stream.encoding.lower() == "utf-8"
    assert "✓ merged".encode() in stream.buffer.getvalue()  # type: ignore[attr-defined]
