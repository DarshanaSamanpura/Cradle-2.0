# SEED-AUTHORING.md — building your agent's initial brain

> The seed is the hardest part of any HippoDb agent. This doc walks
> through what to put in it, what to leave out, and a six-phase
> authoring workflow with a worked example.
>
> Read [`HIPPODB.md`](../reference/HIPPODB.md) first if you don't yet know what a
> fabric / concept / bridge is.

## What goes IN the seed

Five primitives, one file each under `backend/agent/seed/`:

| Primitive    | File          | When you need it                                                                    |
|--------------|---------------|-------------------------------------------------------------------------------------|
| **Concepts** | `concepts.py` | Nouns the agent must reliably recognize that the LLM might paraphrase or hallucinate |
| **Bridges**  | `bridges.py`  | Weighted edges connecting concepts to tools                                          |
| **Intents**  | `intents.py`  | Phrase patterns that should route directly to a tool                                 |
| **Rules**    | `rules.py`    | Typed conditionals (hard gates, guidelines) with confidence + source citation        |
| **Workflows**| `workflows.py`| Multi-step recipes when sequence matters                                             |

## What does NOT belong in the seed

This is what most devs get wrong on first attempt. Skip:

- **Things the LLM reliably knows from training** — general world facts, common-sense reasoning, well-known historical dates. Test by asking GPT-class models the question directly; if the answer is roughly right without help, don't seed it.
- **Things derivable at runtime** — today's date, current weather, account balance, the user's email address.
- **High-volume reference data** — don't seed 10,000 stock tickers, 50,000 medical codes, or every recipe in your database. Fetch via tool. The seed is the agent's *concepts of* a domain, not a copy of the data.
- **Per-user state** — what the user did yesterday, their preferences, their history. That gets written to the fabric by `MemoryRemember` during conversations, not seeded.
- **Anything you're uncertain about** — a 🟡 concept actively poisons recall. Better to add it later when the dev locks the decision.

The honest test: *"would the LLM hallucinate something different if I asked it about this concept directly, or would it say roughly the right thing?"* Seed the first kind, skip the second.

## The six-phase authoring workflow

### Phase 1 — Ontology (concept TYPES)

Enumerate the **types** of concept your domain has. Not instances — types. For most agents this is 4–10 types.

For a **focus-coaching** agent (call it `FocusCoach`):
```python
# Concept types (declared as a comment block in concepts.py)
# DISTRACTION       — synchronous, async-urgent, self-inflicted
# ENERGY_STATE      — peak, valley, depleted
# RECOVERY_RITUAL   — walk, water, single-small-win
# HABIT             — morning anchor, end-of-day review, ...
# EXPERIMENT_PATTERN — ways to test a tiny hypothesis
```

This belongs in your AGENT.md §4. Get it right here and the next four phases write themselves.

### Phase 2 — Foundation (concept INSTANCES)

Fill instances of each type. 5–10 per type at first lock; you'll usually finish Phase 2 with 30–80 concepts.

```python
# backend/agent/seed/concepts.py
CONCEPTS: list[SeedConcept] = [
    # DISTRACTION
    SeedConcept(label="synchronous chat", type="DISTRACTION",
                tags=("slack", "teams", "discord"),
                description="Real-time chat that interrupts deep blocks."),
    SeedConcept(label="email triage", type="DISTRACTION",
                tags=("inbox", "async", "urgent-feeling"),
                description="Email feels async but pulls attention like sync."),
    SeedConcept(label="twitter scrolling", type="DISTRACTION",
                tags=("self-inflicted", "social", "low-value"),
                description="Self-initiated avoidance behavior."),

    # ENERGY_STATE
    SeedConcept(label="peak energy", type="ENERGY_STATE",
                tags=("morning", "creative-work"),
                description="Cognitively sharp, suitable for hard problems."),
    SeedConcept(label="post-lunch valley", type="ENERGY_STATE",
                tags=("afternoon", "low"),
                description="The 1-3pm dip; better for shallow work."),

    # RECOVERY_RITUAL
    SeedConcept(label="ten-minute walk", type="RECOVERY_RITUAL",
                tags=("physical", "no-screen"),
                description="Reset attention with movement and outdoor light."),

    # ... and so on
]
```

### Phase 3 — Relationships (bridges + intents)

Connect concepts to tools. Two flavors:

**Bridges** — weighted concept→tool edges. Default new bridges to `weight=0.7`; promote to 0.85+ once they perform reliably:

```python
# backend/agent/seed/bridges.py
BRIDGES: list[SeedBridge] = [
    SeedBridge("synchronous chat", "coach_design_experiment", weight=0.8,
               description="Slack-eats-day vent → propose tiny experiment."),
    SeedBridge("post-lunch valley", "coach_propose_anchor", weight=0.7,
               description="Low-energy moments → suggest a recovery anchor."),
]
```

**Intents** — phrase-pattern shortcuts when routing is high-confidence:

```python
# backend/agent/seed/intents.py
INTENTS: list[SeedIntent] = [
    SeedIntent(
        phrases=("I lost the afternoon", "the day got away from me",
                 "I didn't get anything done"),
        tool_name="coach_reflect_pattern",
        description="Vent-mode opener — go straight to reflection.",
    ),
]
```

### Phase 4 — Rules (only for rule-heavy domains)

Skip this phase if your domain doesn't have hard gates or codified principles. Rule-heavy domains include accounting (GAAP), medical (clinical guidelines), astrology (classical canon), legal (statutes).

Even a "soft" agent like FocusCoach has at least one rule worth seeding:

```python
# backend/agent/seed/rules.py
RULES: list[SeedRule] = [
    SeedRule(
        label="no_blame_language",
        type="HARD_GATE",
        description="Never use words like 'failed', 'missed', 'wasted' "
                    "when reflecting on the user's day. Always pivot toward "
                    "what the user can do next.",
        source="AGENT.md §10 — user-locked 2026-05-05 (Decision #1)",
        confidence=1.0,
    ),
]
```

**Confidence scale:**
- `1.0` — hard gate, explicit user lock, unambiguous canon
- `0.9` — multi-source classical / well-established
- `0.7` — single classical or canonical source
- `0.5` — contested across canonical sources
- `0.3` — modern synthesis / domain folklore

**Citations are mandatory.** `SeedRule.source` has no default — that's deliberate. Six months later when someone asks "why is this rule here?" the source line is what saves you. Without it, the seed becomes folklore.

### Phase 5 — Workflows (only when sequence matters)

Most agents ship Phase 1 with zero or one workflow. Don't force this phase.

```python
# backend/agent/seed/workflows.py
WORKFLOWS: list[SeedWorkflow] = [
    SeedWorkflow(
        name="vent_to_action",
        description="User vents → reflect pattern → propose anchor → log outcome.",
        steps=("coach_reflect_pattern", "coach_propose_anchor", "log_outcome"),
    ),
]
```

If your agent's interactions are mostly single-tool ("answer this", "do that"), skip workflows entirely. Workflow seeding pays off when multiple sequences exist that the LLM keeps getting wrong without a hint.

### Phase 6 — Tests (the seed-completeness gates)

The seed is code. Test it like code. Three families of test:

**Type coverage** — every concept type has at least N instances:
```python
def test_every_type_has_instances() -> None:
    types_seen = {c.type for c in CONCEPTS}
    expected = {"DISTRACTION", "ENERGY_STATE", "RECOVERY_RITUAL", "HABIT"}
    assert expected.issubset(types_seen)
```

**No orphans** — every concept appears in at least one bridge or intent:
```python
def test_no_orphan_concepts() -> None:
    referenced = {b.concept_label for b in BRIDGES}
    orphans = [c.label for c in CONCEPTS if c.label not in referenced]
    # Allow a few foundational concepts that don't bridge anywhere yet
    assert len(orphans) < 5, f"Too many orphans: {orphans}"
```

**Bridge integrity** — every bridge references a real tool:
```python
def test_bridges_reference_real_tools() -> None:
    tool_names = {t.name for t in TOOLS}
    bad = [b for b in BRIDGES if b.tool_name not in tool_names]
    assert bad == []
```

**Citations** — every rule has a non-empty source:
```python
def test_every_rule_has_a_source() -> None:
    bad = [r.label for r in RULES if not r.source.strip()]
    assert bad == []
```

These four tests sit in `backend/tests/test_seed_completeness.py`. Add them when you have content worth checking — usually after Phase 2.

## Iteration pattern — seed grows over time

Seed isn't a one-shot. Realistic curve:

| Stage             | Concept count |
|-------------------|---------------|
| First lock        | 30–80         |
| Phase 1 done      | 100–300       |
| Phase 2+          | 500–1000+     |
| Reference-heavy*  | 600–2000+     |

*Reference-heavy = a domain with a strict canon the agent must cite accurately
(regulatory text, a scriptural or legal corpus, a fixed medical/financial
rulebook). Strict sourcing requirements push concept count toward the high
end of this range.

The growth loop:
1. Edit `concepts.py` (or whichever file)
2. `make seed` — idempotent loader pushes new entries to HippoDb
3. Test in chat — does the agent recognize the new concept?
4. If yes, promote any related bridge weight from 0.7 → 0.85
5. If no, the LLM was already good enough; remove the concept

## Driving Phase 1 with Claude Code

After the BRD lock, your first big move is the seed. Drive it like this:

> *"For my domain `<X>`, propose ontology first — the concept TYPES,
> not instances. Don't write code. List 4–10 type names with one-line
> descriptions. I'll review the list before we move to Phase 2."*

After you approve the ontology:

> *"Now propose 5–10 instances per type. Show me the table:
> `label | type | tags | description | source`. No code yet — I'll
> review the table before we commit anything."*

After you approve the table:

> *"Add those concepts to `backend/agent/seed/concepts.py`. Update
> AGENT.md §4 to describe the ontology and exclusions. Add the four
> seed-completeness tests from `docs/guides/SEED-AUTHORING.md` Phase 6.
> Commit doc + code together."*

This three-step gating (ontology → instances → code) is the single
biggest thing you can do to prevent garbage seeds.

## Anti-patterns to watch for

- **Seeding instances before agreeing on types.** You end up with a flat soup of unrelated concepts and no way to test coverage.
- **No source on rules.** Six months later: "why does the agent never mention X?" → "because of this rule" → "why?" → silence.
- **Bridging to tools that don't exist.** Tests catch this if you wrote them; otherwise the agent just silently fails to route.
- **Seeding what the LLM already knows.** Bloats the fabric, slows recall, no benefit.
- **Forgetting Phase 6.** No tests = silent seed rot as the agent grows.
