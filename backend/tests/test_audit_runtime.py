"""``make audit``'s agent runtime notes — printed, never failures."""

from __future__ import annotations

from scripts.audit_runtime import effective_env, parse_env, runtime_notes

_OURS = {
    "backend/agent/chat.py": "from agent.runtime.chat_handler import SdkChatHandler",
    "backend/agent/runtime/install.py": "seat_runtime.install_handler(x)\nsetup_assistant.install(y)",
}


def test_single_fabric_projects_get_no_notes() -> None:
    assert runtime_notes({"FABRIC_STRATEGY": "single"}, _OURS) == []
    assert runtime_notes({}, _OURS) == []


def test_a_per_user_project_without_a_key_is_told_its_agents_will_not_run() -> None:
    notes = runtime_notes({"FABRIC_STRATEGY": "per-user"}, _OURS)
    assert len(notes) == 1
    assert "agent seats never run" in notes[0] and "approved by button only" in notes[0]


def test_a_key_and_the_reference_everywhere_gives_no_notes() -> None:
    env = {"FABRIC_STRATEGY": "per-user", "OPENAI_API_KEY": "k"}
    assert runtime_notes(env, _OURS) == []


def test_each_replaced_plug_in_point_is_named() -> None:
    files = {
        "backend/agent/chat.py": "def make_handler(s): return MyHandler()",
        "backend/agent/startup.py": (
            "install_handler(MySeatHandler())\n"
            "setup_assistant.install(mine)\napproval_classifier.install(mine)\n"),
    }
    env = {"FABRIC_STRATEGY": "per-user", "ANTHROPIC_API_KEY": "k"}
    notes = runtime_notes(env, files)
    for part in ("seat handler", "setup assistant", "approval classifier", "chat handler"):
        assert any(f"The {part} is the project's own" in n for n in notes), part


def test_the_environment_wins_over_the_env_file() -> None:
    content = "# comment\nFABRIC_STRATEGY=single\nANTHROPIC_API_KEY=\nOTHER='x'\n"
    assert parse_env(content)["OTHER"] == "x"
    env = effective_env(content, {"FABRIC_STRATEGY": "per-user", "ANTHROPIC_API_KEY": "k",
                                  "UNRELATED": "y"})
    assert env["FABRIC_STRATEGY"] == "per-user" and env["ANTHROPIC_API_KEY"] == "k"
    assert "UNRELATED" not in env
