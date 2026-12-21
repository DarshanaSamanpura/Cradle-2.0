"""Tool implementations, one domain per file, and the adapter they run through.

See ``backend/CLAUDE.md`` → "Tool decomposition". ``adapter.py`` is the
mechanics every agent's tool call passes: it builds the agent's principal and
runs the call through ``@requires``.
"""
