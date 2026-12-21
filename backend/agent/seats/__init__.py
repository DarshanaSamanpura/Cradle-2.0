"""Agent seats at work — the runtime that turns business events into agent runs.

DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md. ``runtime.py`` routes events to
subscribed seats and runs their agents on worker threads; ``claims.py`` makes
sure one seat works one case at a time; ``routing.py`` caches who subscribes to
what. Declaring subscriptions is a capability, in ``services/agent_seats/``.
"""
