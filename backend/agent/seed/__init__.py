"""Seed package — the agent's initial brain.

DERIVED FROM AGENT.md §4 (Domain knowledge) and §5 (Capabilities).

Five primitives, one file each:

- ``concepts.py``   nouns the agent must reliably recognize
- ``bridges.py``    weighted concept→tool routing edges
- ``intents.py``    phrase patterns → tool routing shortcuts
- ``rules.py``      typed conditionals (hard gates, guidelines) with
                    confidence weights and source citations
- ``workflows.py``  multi-step recipes across tools when sequence matters

See ``docs/guides/SEED-AUTHORING.md`` for the six-phase authoring workflow
(Ontology → Foundation → Relationships → Rules → Workflows → Tests).

What does NOT belong in the seed:
- Things the LLM reliably knows from training
- Things derivable at runtime (current weather, today's date)
- High-volume reference data (fetch via tool, don't pre-load)
- Per-user state (written by MemoryRemember during conversations)
- Anything you're uncertain about — better to add later when locked
"""
