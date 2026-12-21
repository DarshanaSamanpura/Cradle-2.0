"""A fixture service domain, standing in for the business domains Cradle ships none of.

The authorization framework has to be exercised against real decorated functions,
and the template deliberately contains no business logic to decorate. These are
not examples for developers to copy — `agent/services/__init__.py` documents the
conventions — they exist so the suite can test the machinery.

Deliberately NOT under `agent/services/`: `register_functions.py` walks that tree
to build the registry, and fixture capabilities must never appear in a real
project's `functions.json`.
"""
