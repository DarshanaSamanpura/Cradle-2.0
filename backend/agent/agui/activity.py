"""What the person reads while an agent uses a tool (CRADLE-DECISIONS.md #112).

Worked out from the tool's name alone, never its arguments: the SDK's own status
line quotes them ("Creating account \"…\""), and what an agent is looking at is the
audit log's to keep, not the screen's. A project's tool reads as its name in words
("read_invoice" → "Read invoice").
"""

from __future__ import annotations

#: The fill tool's name — the fill itself is streamed as its tool call (#100).
FILL_TOOL = "fill_form"
#: A buddy consulting the Screen Assistant — streamed as its own call (#115).
CONSULT_TOOL = "ask_screen_assistant"

_LABELS = {
    "search_documents": "Searching documents",
    "read_document": "Reading a document",
    "discover_more_tools": "Looking for the right tool",
    "ask_owner": "Asking for a decision",
    FILL_TOOL: "Filling the form",
    CONSULT_TOOL: "Asking the Screen Assistant",
}


def label(tool: str) -> str:
    """The status line for ``tool``."""
    if tool in _LABELS:
        return _LABELS[tool]
    if tool.startswith("memory_"):
        return "Checking memory"
    words = tool.replace("_", " ").strip()
    return words[:1].upper() + words[1:] if words else "Working"
