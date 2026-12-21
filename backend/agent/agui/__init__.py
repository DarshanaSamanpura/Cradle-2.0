"""Chat over AG-UI (CRADLE-DECISIONS.md #112).

A person's chat with an agent is an AG-UI run: the client posts a ``RunAgentInput``
and reads back a stream of AG-UI events. ``run_input`` turns the request into a Cradle
turn — only the person's new message, never the history a client sends; ``events``
turns the chat handler's stream into AG-UI events; ``http`` serves them as SSE.
The routes are ``agent/routes/agui_routes.py``.
"""
