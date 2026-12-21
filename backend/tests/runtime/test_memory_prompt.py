"""Where an agent seat's memory instructions sit in its prompt (CRADLE-DECISIONS.md
#106): after what people corrected; for the Screen Assistant, after its fixed rule,
which they add to and never replace. And what the setup assistant drafts them from."""

from __future__ import annotations

from agent.runtime.assistants import SETUP_TOOL
from agent.runtime.prompts import screen_prompt, seat_prompt, setup_prompt
from agent.setup_assistant import PROPOSAL_KINDS, SetupContext


def test_a_seat_reads_them_after_what_people_corrected() -> None:
    prompt = seat_prompt("Intake", "Draft job cards.")
    assert "## What people corrected\n{lessons}\n\n## What you remember\n{memory}\n" in prompt


def test_the_screen_assistant_keeps_its_fixed_rule_first() -> None:
    for prompt in (screen_prompt("Screen Assistant", "Help."),
                   screen_prompt("Screen Assistant", "Help.", "Price a part")):
        rule = prompt.index("never one customer's or one record's names")
        own = prompt.index("{memory}")
        assert rule < own
        assert "add to this; they never set it aside." in prompt[rule:own]
        assert "never remembered: remember at most which section answered" in prompt[rule:own]
        assert prompt.count("{memory}") == 1


def test_without_a_menu_the_screen_assistant_does_not_call_it_empty() -> None:
    """CRADLE-DECISIONS.md #108: a screen that sends no menu is unknown, not empty."""
    prompt = screen_prompt("Screen Assistant", "Help.")
    assert "When the screen sends no `menu`, you do not know their menu" in prompt


def test_the_setup_assistant_drafts_from_the_seat_and_links_only_declared_kinds() -> None:
    context = SetupContext(
        seat_id="s", title="Intake", reports_to="Service Advisor", delegated={},
        subscriptions=(), budgets=(), deadline_hours=24, delegable=(), subscribable=(),
        piles=(), capabilities={}, description="Draft job cards.",
        memory={"remember": "Repeat complaints."},
        anchors=({"kind": "vehicle", "trigger": "a specific vehicle"},),
        open_loops="Nothing.", gap_topics=({"topic": "labour_list", "description": "x"},))
    prompt = setup_prompt(context)
    for fact in ('"memory_instructions_now"', '"anchor_kinds"', '"waiting_on_now"',
                 '"gap_topics"', "Repeat complaints.", "a specific vehicle", "labour_list"):
        assert fact in prompt
    assert "never invent one" in prompt
    assert "When a describe change has been accepted, offer updated memory" in prompt
    fields = SETUP_TOOL["input_schema"]["properties"]["proposal"]["properties"]
    assert set(fields["kind"]["enum"]) == set(PROPOSAL_KINDS)
    assert {"remember", "never_remember", "link_to", "look_first", "links", "missing"} <= set(fields)
