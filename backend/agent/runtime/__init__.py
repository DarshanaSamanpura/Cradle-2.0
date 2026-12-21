"""The reference agent runtime — Cradle's own wiring of the SDK.

DERIVED FROM AGENT.md §7 (→ Models), docs/reference/VIRTUAL-EMPLOYEES.md §4 and
§6, docs/protocols/SDK-LINKAGE.md, CRADLE-DECISIONS.md #12, #13, #45.

Two of the four plug-in points live here:

- ``chat_handler.SdkChatHandler`` — a person chatting, either with one of their
  agent seats (its fabric, its delegated tools, its limits) or, with no seat
  named, with their own memory and the memory tools only.
- ``seat_handler.ReferenceSeatHandler`` — an agent seat doing its job when a
  business event wakes it.

Both build a ``BaseAgent`` directly (``session.py``) rather than through
``AgentRunner``: from the SDK a Cradle agent takes only the memory tools and
``discover_more_tools``, and every project tool runs through
``agent.toolkits.adapter.AgentAdapter`` as the agent's own principal
(``tools.py``) — never with the authority of whoever is talking to it.

A project replaces either piece by installing its own: ``make_handler`` in
``agent/chat.py`` for chat, ``agent.seats.runtime.install_handler`` for seats.
"""
