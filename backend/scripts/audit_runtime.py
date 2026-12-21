"""Agent runtime notes for ``make audit`` — printed on every run, never failures.

DERIVED FROM docs/reference/AGENT-RUNTIME.md and CRADLE-DECISIONS.md #46.

A per-user project with no LLM provider key runs, but its agents do nothing:
chat echoes, agent seats are never run, there is no setup assistant, and inbox
items can only be decided by button. That is a fine state while building, and
a broken one in production — so ``make audit`` says so plainly instead of
failing. It also names each plug-in point the project replaced with its own,
which AGENT.md §7 → Models should explain.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

PROVIDER_KEYS = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "XAI_API_KEY", "GOOGLE_API_KEY",
                 "GEMINI_API_KEY", "COHERE_API_KEY", "MISTRAL_API_KEY")

# (plug-in point, the call that installs a project's own)
_REPLACEMENTS = (
    ("seat handler", "install_handler("),
    ("setup assistant", "setup_assistant.install("),
    ("approval classifier", "approval_classifier.install("),
)
# Files allowed to make those calls without it meaning "replaced": the seams
# themselves and Cradle's reference wiring.
_OURS = ("agent/runtime/", "agent/seats/runtime.py", "agent/setup_assistant.py",
         "agent/approval_classifier.py")


def parse_env(content: str) -> dict[str, str]:
    """``KEY=value`` lines of a .env file, comments and blanks skipped."""
    values: dict[str, str] = {}
    for line in content.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip().strip("'\"")
    return values


def effective_env(env_content: str, environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """The .env values with the process environment on top, as the app sees them."""
    merged = parse_env(env_content)
    merged.update({k: v for k, v in (os.environ if environ is None else environ).items()
                   if k in PROVIDER_KEYS or k == "FABRIC_STRATEGY"})
    return merged


def _ours(path: str) -> bool:
    normal = path.replace("\\", "/")
    return any(part in normal for part in _OURS)


def runtime_notes(env: Mapping[str, str], py_files: Mapping[str, str]) -> list[str]:
    """What the agent runtime will and won't do in this project, in plain words."""
    if env.get("FABRIC_STRATEGY", "single").strip().lower() != "per-user":
        return []
    notes: list[str] = []
    if not any(env.get(k, "").strip() for k in PROVIDER_KEYS):
        notes.append(
            "No LLM provider key is set: chat answers by echo, agent seats never run, there "
            "is no setup assistant, and inbox items are approved by button only. Set a key "
            "and the models in backend/.env (AGENT.md §7 → Models).")
    for label, call in _REPLACEMENTS:
        if any(call in content for path, content in py_files.items() if not _ours(path)):
            notes.append(f"The {label} is the project's own, not Cradle's reference — "
                         "AGENT.md §7 → Models should say why.")
    chat = next((c for p, c in py_files.items() if p.replace("\\", "/").endswith("agent/chat.py")),
                "")
    if chat and "SdkChatHandler" not in chat:
        notes.append("The chat handler is the project's own, not Cradle's reference — "
                     "AGENT.md §7 → Models should say why.")
    return notes
