# HIPPODB.md — what your agent's brain actually is

> A short primer for developers using Cradle. CLAUDE.md tells the AI
> *how* to work in this repo; this file tells the human (and the AI on
> first read) *what* HippoDb is and how to think about it.

## One-paragraph version

HippoDb is a **semantic memory engine** modeled on the hippocampus. Each
agent (or each *user* of an agent) gets a **fabric** — an isolated graph
of concepts, intents, bridges, and workflows. The agent reads the fabric
to ground its responses and writes back into it as conversations happen.
"Seed" is the starting state of a fabric: the canonical concepts of the
domain, written by the developer. Everything past seed time grows
through use.

## Getting access

Your agent reaches HippoDb through two settings in `backend/.env`:

- `HIPPODB_URL` — the engine. `.env.example` points at the hosted engine,
  `https://hypoapi.luthen.ai`.
- `HIPPODB_API_KEY` — the hosted engine refuses every call without one.
  **To get a key, email [dev@behaviol.com](mailto:dev@behaviol.com).**
  A local engine needs no key.

Until memory is reachable, the app still runs: with no model key set, chat answers
through the built-in echo handler, so you can build and test the screens first.

## The five primitives

| Primitive | Lives in `agent/seed/` as | What it represents |
|---|---|---|
| **Concept**  | `concepts.py`  | A noun the agent knows about: `bill payment`, `birth_chart`, `customer`. Has a `label`, `type`, `tags`, `description`. |
| **Intent**   | `intents.py`   | A user phrase pattern → tool routing hint: *"pay my electricity"* → `finance_pay_bill`. |
| **Bridge**   | `bridges.py`   | Weighted concept→tool edge: bridges `"bill payment"` to `finance_pay_bill` with `weight=0.85`. |
| **Workflow** | `bridges.py` (or its own file) | Multi-step recipe across tools: *"pay and reconcile"* = `finance_pay_bill` → `finance_log_payment`. |
| **Rule**     | seed (varies) | A typed conditional, e.g. domain rules in astrology, classification rules in finance. Confidence-weighted. |

A Cradle agent's `agent/seed/` folder ships with `concepts.py` only —
add the others as the agent grows.

## Edges are typed

Every edge in a fabric carries an **`EdgeType`** (semantic category) and
an **`EdgeStatus`** (lifecycle stage). The brain visualizer colors edges
by type so a workflow chain doesn't look like a random co-occurrence.

| EdgeType | Used for |
|---|---|
| `RELATED_TO` | Generic associative — the legacy default. Most edges still land here. |
| `PRECEDES` / `FOLLOWS` | Workflow steps, temporal ordering. |
| `IS_A` / `PART_OF` | Taxonomy and meronymy. |
| `CO_OCCURS_WITH` | Concepts that activated together — emitted by the rule engine. |
| `SIMILAR_TO` | Semantic neighbors — also rule-engine emitted. |
| `DUPLICATE_OF` / `IDENTITY_OF` | Identity merges from `memory_resolve_conflict`. |
| `CAUSES` / `CAUSED_BY`, `CONTRADICTS`, `MENTIONED_BY` | Domain-specific semantics. |

EdgeStatus moves through `PROVISIONAL → CONSOLIDATED → LOCKED` as the
brain becomes more confident, with `ARCHIVED` for retired edges.

**You usually don't need to think about edge type.** During natural-
language ingest the rule engine picks the right type from candidate
sourcers (ExactLabel, SemanticNeighbor, FactOverlap, CoActivation,
ClusterMember). The seed loader can declare types via
`SeedBridge.edge_type` for structural edges that the rule engine can't
infer (workflow steps as `PRECEDES`, etc.).

## Aliases

A concept can carry **aliases** — alternative names for the same thing.
Identity-dedup uses these to merge cross-language or cross-locale
duplicates the agent might otherwise write under different titles
(`paiement de facture` and `bill payment` resolve to the same concept).

`SeedConcept.aliases` is a tuple of strings; default is empty (no schema
cost for monolingual single-name concepts):

```python
SeedConcept(
    label="bill payment",
    type="DOMAIN",
    aliases=("paiement de facture", "factuur betalen"),
)
```

## Anchoring user data to domain seeds

Three different mechanisms write edges into the brain. Understanding
which one is doing what saves you a lot of debugging.

| Path | Trigger | Status when created | Type chosen by |
|---|---|---|---|
| **Inferred** (rule engine) | Statistical patterns at ingest — semantic similarity, fact overlap, co-activation | `PROVISIONAL` → `CONSOLIDATED` on repeat | Rule (`semantic_relation`, `fact_similarity`, …) |
| **Asserted** (anchor tool) | LLM declares a typed edge after `memory_remember` | **`CONSOLIDATED` immediately** | Caller — your `seed/anchors.py` table |
| **Structural** (cluster system) | Concept placed in a cluster | `CONSOLIDATED` | Engine — always `HAS_PART` / `PART_OF` |

The three paths produce **different edges, not duplicate ones**, and
they cooperate by design. In the rare case the rule engine and the
anchor tool both write the same pair, the existing edge wins — type
stays put, weight bumps if the new write is stronger. Type promotion
goes through `EdgeMutator`, not casual `link()` calls.

### Why anchoring matters

When the LLM remembers a user-data instance — *"Com Bank Acc - Commercial
Bank"* with type `FINANCE` — it lands in the brain connected only to
its cluster hub at low weight (~0.2). Spreading activation from the
domain seed `bank account` walks toward the high-weight tool bridges
(0.7-0.9) before reaching the user's actual account. So *"show me my
accounts"* surfaces tool descriptions instead of HER accounts. The
anchor edge — *"Com Bank Acc - Commercial Bank IS_A bank account
@ 0.8"* — is what closes that gap.

### How to wire it in your agent

1. **Declare the vocabulary** in `agent/seed/anchors.py`. One
   `SeedAnchor` per (concept-shape → domain-seed) mapping:
   ```python
   ANCHORS = [
       SeedAnchor(trigger="a specific bank/cash/credit account",
                  to="bank account", edge_type="IS_A", weight=0.8),
       SeedAnchor(trigger="a household task the user creates",
                  to="household task", edge_type="IS_A", weight=0.8),
   ]
   ```
2. **The role prompt picks it up automatically.** `agent/role.py`'s
   `system_prompt()` reads `ANCHORS` and renders an instruction table
   when non-empty. Empty list → no prompt growth.
3. **Nothing to register.** `agent/memory_anchor.py` ships a generic
   `MemoryAnchor` BaseTool, which the reference runtime registers for
   every agent and makes always-on whenever `ANCHORS` is non-empty
   (`agent/runtime/session.py`). The LLM then calls it after every
   `memory_remember` per the role prompt.

### When to skip anchors

Some concepts have no clean domain seed — preferences, nicknames,
generic notes, communication style. Forcing a wrong anchor pulls
recall in the wrong direction forever. Better to leave them
unanchored and let the rule engine + cluster hub carry them. The
role prompt's anchor section explicitly tells the LLM to skip in
these cases.

## Fabric strategy

Two modes, set once via the wizard (`make init` defaults to per-user):

- **per-user** — each user gets `user_<id>`. Their conversations and learned patterns stay private. Required for any consumer-facing agent, and for authorization, the org chart and agents, which exist only in this mode.
- **single** — one shared fabric called `shared`. All users see the same brain, and there are no accounts. Only for a single-user tool.

The choice flows through `agent/fabric.py:resolve_fabric_name()`. That function is the single place the rule lives — change it once and every callsite updates.

## Write path — what happens when a user says something

1. User submits a message as an AG-UI run (`POST /api/agui/...`, `CRADLE-DECISIONS.md` #112).
2. `agent/chat.py:ChatHandler.respond()` runs the message through the
   LLM. The LLM may call tools, which can read or write the fabric via
   the SDK's `MemoryRemember` / `MemoryThink` helpers.
3. **Rule-engine link formation** (engine-side): each new concept gets
   typed edges automatically — co-occurrence edges from concepts that
   activated in the same batch, semantic-neighbor edges from embedding
   similarity, fact-overlap edges from shared attribute keys, and so on.
   The agent does NOT need to call `memory_link` for natural-language
   ingest — that's only for declared structural edges (workflow steps,
   concept→tool bridges) the rule engine can't infer.
4. **Identity-check pipeline** (SDK-side): each new concept written
   gets `_identity_status=PENDING`. An async background job runs an
   LLM decider over recent ingests, looks for cross-label duplicates
   (e.g., *"bill payment"* in English and *paiement de facture* in
   French), and merges or flags conflicts. Concepts with `aliases`
   help the decider — it can match on alias as well as label.
5. Conversation turns are stored in the fabric's `conversation_log`.
   That log + `load_recent_context` is the **real short-term memory**
   — there's no separate ST/LT layer (deprecated).

## Read path — how the agent grounds a response

1. `MemoryThink` queries the fabric for concepts relevant to the user's
   message (semantic similarity over the embedded concept labels +
   descriptions).
2. The result includes `_identity_status` markers. Concepts marked
   SUPERSEDED_BY are filtered out. Concepts with unresolved conflicts
   produce a `_warnings` field the role prompt can surface to the user.
3. The matched concepts, intents, bridges, and workflows form the
   "active context" injected into the LLM's system prompt for this
   turn.

## Conflicts — when memory disagrees with itself

Two always-on tools surface conflicts to the user:
- `memory_list_conflicts` — returns pending conflicts with a
  `suggested_question` per record so the role prompt can ask
  naturally.
- `memory_resolve_conflict` — accepts `a/b/first/uuid/both/separate`
  to apply the user's resolution.

These exist because bilingual / cross-locale fabrics inevitably
duplicate concepts under different labels. Auto-merge is fine when
confidence is high; below threshold, the user is the tiebreaker.

## What a seat learns from corrections

When a person corrects an agent seat's proposal before approving it, Cradle keeps the
correction (`CRADLE-DECISIONS.md` #96) and, unless it was marked a one-off, writes it
into **that seat's own fabric** (`agent/seats/lessons.py`, #97): one concept of type
`LESSON`, labelled `Correction <id> to <capability>`, tagged `correction` and the
capability, with a fact per changed field ("from X to Y"), the person's words (`why`)
and who corrected it. The agent recalls it like anything else it remembers. Because
recall depends on how a search is phrased, the five newest lessons are also put in the
seat's prompt every turn. HippoDb deletes nothing: a withdrawn lesson gets a
`withdrawn` fact on the same concept, and drops out of the prompt at once.

## What a seat keeps, per seat

What an agent writes into its fabric is steered by **that seat's memory instructions**
(`CRADLE-DECISIONS.md` #106), agreed with its manager and read on every turn: what to
remember, what never to (re-read the records instead; never personal details such as
contact or payment details), which kinds of thing to link what it keeps to, and what to
recall before which piece of work. The **Link it to** part names only the kinds this
page's anchors declare (`agent/seed/anchors.py`), so it says *which* links matter for that
seat while the anchoring section says *how* to make them. There is no fabric-wide policy:
two seats on one chart may keep quite different things. A kind of thing a seat would need
to link to but the project has not declared is a project change — add the anchor and its
seed concept — never something the agent invents.

## Documents a seat knows

**Documents are not kept in HippoDb** (`CRADLE-DECISIONS.md` #107, replacing #103's
loading). A project names, in its own `agent/knowledge.py`, which documents a kind of seat
knows — a seat kind or a template position, each with Markdown files or folders:

```python
KNOWLEDGE = {
    "screen_assistant": ["docs/manual"],
    "garage:ap_clerk": ["docs/supplier-policy.md"],
}
```

Their sections are indexed in the app's PostgreSQL (`document_sections`, pgvector) and
read with the tools `search_documents` and `read_document` — `docs/reference/AGENT-RUNTIME.md`
→ "Documents a seat knows". Help used to be written into each seat's fabric as `HELP`
concepts (#103); `/think` returns a concept's label and facts but not its description, so
the text never reached the model. Concepts a project's fabrics already hold from that stay
there, unused. A document index is not a second memory store: it holds only what the files
say and is rebuilt from them. What an agent learns — including what it learns from reading
a document — is remembered here as usual.

## What HippoDb is *not*

- **Not a vector database.** It uses embeddings under the hood, but
  the unit of storage is a typed concept with edges, not a free-text
  chunk.
- **Not an event log.** Events flow through `conversation_log`;
  long-lived state lives in concepts.
- **Not a graph database for analytics.** It's tuned for *recall* per
  conversation turn, not for offline traversal.

## Where to read more

- **The SDK** that talks to the engine: [`hippodb-agent-sdk` on PyPI](https://pypi.org/project/hippodb-agent-sdk/)
- **The engine itself** (HippoDb, the Java service listening on port 7700) is
  maintained outside this template. For an API key to the hosted engine, or
  questions about the engine, email [dev@behaviol.com](mailto:dev@behaviol.com).

## Quick reference for Claude Code

When the dev says *"Add a concept"* — edit `backend/agent/seed/concepts.py`,
update `AGENT.md §4`, write a test pinning the concept's presence, then
run `make seed` to push it to the running fabric.

**Per-user seeding is automatic at registration — and re-checked at every
login.** `POST /api/register` calls `scripts/seed_load.run()` synchronously
for the new user's fabric before returning a token (see `AGENT.md §8`) —
nobody needs to remember to run `make seed` by hand for a brand-new user.
`POST /api/login` calls the same function again for returning users: since
`seed_load.run()` now starts by calling `HippoClient.create_fabric()` (and
swallows the "already exists" case — the SDK's own idiom, see
`seed_load._SdkAdapter.ensure_fabric`), this doubles as a self-healing check
— if that user's fabric was deleted out-of-band on the HippoDb side, login
silently recreates and reseeds it instead of the app quietly losing all
personalization for that user forever (see `docs/protocols/SDK-LINKAGE.md`'s known
issue #3 for the fuller story). A failure here is logged and otherwise
ignored — it never blocks login, since a memory-fabric hiccup is not a
reason to lock a user out of an account that already exists. `make seed
--user-id <id>` still exists for manual backfill/re-seed, and for the
shared fabric in single mode (which has no login endpoint to piggyback on).

When the dev says *"My agent should remember X"* — that's a §6 (Memory
model) decision. Ask whether X is a concept (long-lived), a per-turn
context fact (conversation_log handles it), or a derivation (no storage,
recompute each time). Don't write to memory for things the agent can
recompute.

When the dev says *"It's hallucinating concept Y"* — check whether Y is
in the seed. The agent will not know about anything not in the fabric
unless the LLM is making it up. Add Y to seed (with citation if you
have a source) and it stops hallucinating.
