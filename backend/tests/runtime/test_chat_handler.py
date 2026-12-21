"""The reference chat handler: a person with their agent seat, or their memory."""

from __future__ import annotations

from typing import Any

import pytest

from agent.authz import Principal
from agent.authz.permissions import Permissions
from agent.chat import ChatHandler, ChatTarget, StreamEvent
from agent.runtime import chat_handler as chat_mod
from agent.runtime import seat_context as seat_context_mod
from agent.runtime import session as session_mod
from agent.runtime.chat_handler import SdkChatHandler
from agent.screens import fills
from agent.screens.access import NO_LOOKUPS
from agent.screens.description import DATA_LINE, ScreenDescription
from agent.settings import Settings
from agent.tools import CustomTool
from tests.fixtures.forms import EXAMPLE_FORM, declare
from tests.runtime.fakes import FakeAdapter, FakeHippo, ScriptedLlm


def read_invoice(principal: Principal, invoice_id: str) -> dict[str, Any]:
    return {}


def match_invoice(principal: Principal, invoice_id: str, purchase_order: str) -> dict[str, Any]:
    return {}


_READ = CustomTool("read_invoice", "Read one invoice.", read_invoice)
_MATCH = CustomTool("match_invoice", "Match an invoice to a PO.", match_invoice)


@pytest.fixture
def llm(monkeypatch: pytest.MonkeyPatch) -> dict[str, ScriptedLlm]:
    import hippodb_agent.memory.client as client_mod

    FakeHippo.instances.clear()
    monkeypatch.setattr(client_mod, "HippoClient", FakeHippo)
    box = {"llm": ScriptedLlm()}

    async def no_seed(_settings: Settings, _fabric: str) -> None:
        return None

    monkeypatch.setattr(session_mod, "build_llm", lambda _s, model="": box["llm"])
    monkeypatch.setattr(session_mod, "_seed_once", no_seed)
    monkeypatch.setattr(seat_context_mod, "describe_memory", lambda seat: f"Memory of {seat}.")
    return box


def _target(adapter: FakeAdapter) -> ChatTarget:
    return ChatTarget(seat_id="seat-1", agent_id="agent-1", title="AP Matching",
                      job="Matches invoices to purchase orders.", fabric="acme_seat_1",
                      adapter=adapter)


async def _said(handler: SdkChatHandler, text: str, target: ChatTarget | None = None,
                user: str = "u1") -> list[str | StreamEvent]:
    return [c async for c in handler.respond(text, user, target)]


async def _say(handler: SdkChatHandler, text: str, target: ChatTarget | None = None,
               user: str = "u1") -> str:
    return "".join(c for c in await _said(handler, text, target, user) if isinstance(c, str))


def test_the_reference_handler_is_a_chat_handler() -> None:
    assert isinstance(SdkChatHandler(Settings()), ChatHandler)


@pytest.mark.asyncio
async def test_talking_to_an_agent_seat_acts_as_the_agent(llm: dict[str, Any]) -> None:
    llm["llm"] = ScriptedLlm(("read_invoice", {"invoice_id": "4471"}), "It is open.")
    adapter = FakeAdapter(tools_offered=[_READ])
    handler = SdkChatHandler(Settings(fabric_strategy="per-user"))

    assert await _say(handler, "Is 4471 open?", _target(adapter)) == "It is open."

    principal, name, args = adapter.calls[0]
    assert (principal, name, args) == ("principal:agent-1", "read_invoice",
                                       {"invoice_id": "4471"})
    system = llm["llm"].seen_systems[0]
    assert "AP Matching" in system and "Matches invoices to purchase orders." in system
    assert FakeHippo.instances[-1].fabric == "acme_seat_1"


@pytest.mark.asyncio
async def test_with_no_seat_named_the_person_talks_to_their_own_memory(
    llm: dict[str, Any],
) -> None:
    llm["llm"] = ScriptedLlm("Hi.")
    settings = Settings(fabric_strategy="per-user", agent_name="acme", app_env="LOCAL")
    handler = SdkChatHandler(settings)
    assert await _say(handler, "hello", user="u7") == "Hi."
    assert FakeHippo.instances[-1].fabric == "local_acme_user_u7"
    assert not any(n in llm["llm"].seen_tools[0] for n in ("read_invoice", "match_invoice"))
    # It is told so, or it answers as an assistant outside the system (#84, F43).
    system = llm["llm"].seen_systems[0]
    assert "## What this chat is" in system
    assert "cannot see, search or change any of the organization's records" in system
    assert "run no schedules, reminders or follow-ups" in system


@pytest.mark.asyncio
async def test_the_session_is_kept_while_the_agents_tools_stay_the_same(
    llm: dict[str, Any],
) -> None:
    adapter = FakeAdapter(tools_offered=[_READ])
    handler = SdkChatHandler(Settings(fabric_strategy="per-user"))
    await _say(handler, "one", _target(adapter))
    await _say(handler, "two", _target(adapter))
    assert len(FakeHippo.instances) == 1

    adapter.tools_offered.append(_MATCH)  # a delegation was added
    await _say(handler, "three", _target(adapter))
    assert len(FakeHippo.instances) == 2


@pytest.mark.asyncio
async def test_each_turn_acts_with_the_principal_resolved_for_that_turn(
    llm: dict[str, Any],
) -> None:
    llm["llm"] = ScriptedLlm(("read_invoice", {"invoice_id": "1"}), "ok",
                             ("read_invoice", {"invoice_id": "2"}), "ok")
    resolved = iter(["principal:first", "principal:second"])

    class Rotating(FakeAdapter):
        def principal(self, agent_id: str) -> Any:
            return next(resolved)

    adapter = Rotating(tools_offered=[_READ])
    handler = SdkChatHandler(Settings(fabric_strategy="per-user"))
    await _say(handler, "a", _target(adapter))
    await _say(handler, "b", _target(adapter))
    assert [c[0] for c in adapter.calls] == ["principal:first", "principal:second"]


@pytest.mark.asyncio
async def test_an_agent_without_a_live_seat_says_so(llm: dict[str, Any]) -> None:
    handler = SdkChatHandler(Settings(fabric_strategy="per-user"))
    reply = await _say(handler, "hi", _target(FakeAdapter(unavailable=True)))
    assert reply.startswith("This agent cannot act right now:")


@pytest.mark.asyncio
async def test_a_session_that_will_not_build_ends_the_turn_with_a_message(
    llm: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def hangs(*_args: Any) -> Any:
        raise TimeoutError

    monkeypatch.setattr(chat_mod, "open_session", hangs)
    reply = await _say(SdkChatHandler(Settings(fabric_strategy="per-user")), "hi")
    assert reply == session_mod.TIMED_OUT


@pytest.mark.asyncio
async def test_the_oldest_session_is_dropped_beyond_the_cap(
    llm: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(chat_mod, "_MAX_SESSIONS", 2)
    handler = SdkChatHandler(Settings(fabric_strategy="per-user"))
    for user in ("a", "b", "c"):
        await _say(handler, "hi", user=user)
    assert len(handler._sessions) == 2
    assert not any(key.endswith("_user_a") for key in handler._sessions)


# ── The Screen Assistant (CRADLE-DECISIONS.md #99) ──────────────────


ASKER = Principal(id="u1", kind="human", permissions=Permissions())
_FORM = {"id": "example_estimate", "title": "Estimate", "fields": [
    {"name": "labour_hours", "label": "Labour hours"},
    {"name": "notes", "value": "brakes", "typed_by_person": True}]}


def _screen(adapter: FakeAdapter, form: dict[str, Any] | None = None,
            form_id: str | None = None) -> ChatTarget:
    screen = ScreenDescription.model_validate(
        {"page": "/estimates/12", **({"form": form} if form else {})})
    adapter.real = True
    return ChatTarget(seat_id="seat-sa", agent_id="agent-sa", title="Screen Assistant",
                      job="Helps every person on the screen they are on.",
                      fabric="acme_seat_sa", adapter=adapter, screen=screen, form_id=form_id,
                      requester=ASKER)


@pytest.fixture
def example_form(monkeypatch: pytest.MonkeyPatch) -> None:
    declare(monkeypatch, EXAMPLE_FORM)


@pytest.mark.asyncio
async def test_each_person_has_their_own_session_on_the_screen_assistant(
    llm: dict[str, Any],
) -> None:
    llm["llm"] = ScriptedLlm("a", "b", "c")
    handler = SdkChatHandler(Settings(fabric_strategy="per-user"))
    adapter = FakeAdapter(tools_offered=[_READ])
    await _say(handler, "hi", _screen(adapter), user="u1")
    await _say(handler, "again", _screen(adapter), user="u1")
    await _say(handler, "hi", _screen(adapter), user="u2")

    assert sorted(handler._sessions) == ["screen:seat-sa:u1:", "screen:seat-sa:u2:"]
    first, second = (handler._sessions[k][0] for k in sorted(handler._sessions))
    assert first.lock is not second.lock  # one person never waits on another
    assert {h.fabric for h in FakeHippo.instances} == {"acme_seat_sa"}  # one memory
    assert not any("read_invoice" in seen for seen in llm["llm"].seen_tools)  # help only
    system = llm["llm"].seen_systems[0]
    assert "Screen Assistant" in system and "never one customer's" in system


@pytest.mark.asyncio
async def test_screen_assistant_turns_stay_out_of_the_shared_conversation_log(
    llm: dict[str, Any],
) -> None:
    import asyncio

    llm["llm"] = ScriptedLlm("Go to Estimates.", "Hello.")
    handler = SdkChatHandler(Settings(fabric_strategy="per-user"))
    await _say(handler, "how?", _screen(FakeAdapter()), user="u1")
    await _say(handler, "hello", _target(FakeAdapter()), user="u1")
    await asyncio.sleep(0.05)  # the SDK logs fire-and-forget
    screen_hippo, seat_hippo = FakeHippo.instances
    assert "log_conversation" not in screen_hippo.calls
    assert "log_conversation" in seat_hippo.calls  # every other agent still logs


@pytest.mark.asyncio
async def test_every_chat_run_records_who_asked(
    llm: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    from agent.seats import runs

    started: list[runs.RunStart] = []
    real_start = runs.start

    def start(run: runs.RunStart) -> runs.RunMeter:
        started.append(run)
        return real_start(run)

    monkeypatch.setattr(runs, "start", start)
    llm["llm"] = ScriptedLlm("a", "b")
    handler = SdkChatHandler(Settings(fabric_strategy="per-user"))
    await _say(handler, "hi", _screen(FakeAdapter()), user="u1")
    await _say(handler, "hi", _target(FakeAdapter()), user="u2")
    assert [(r.seat_id, r.trigger, r.requested_by) for r in started] == [
        ("seat-sa", "chat", "u1"), ("seat-1", "chat", "u2")]


@pytest.mark.asyncio
async def test_a_screen_turn_reads_the_screen_as_data_and_offers_no_fill_without_a_form(
    llm: dict[str, Any],
) -> None:
    llm["llm"] = ScriptedLlm("Open Parts from the menu.")
    handler = SdkChatHandler(Settings(fabric_strategy="per-user"))
    await _say(handler, "How do I add a part?", _screen(FakeAdapter()), user="u1")
    turn = llm["llm"].seen_messages[0][-1]["content"]
    assert DATA_LINE in turn and "/estimates/12" in turn
    assert turn.index(DATA_LINE) < turn.index("How do I add a part?")
    assert "fill_form" not in llm["llm"].seen_tools[0]
    assert "Filling the open form" not in llm["llm"].seen_systems[0]
    system = llm["llm"].seen_systems[0]  # what the person may not see, and how to say so (#105)
    assert f"## What this person may not see\n{NO_LOOKUPS}" in system
    assert "Never say something does not exist" in system
    assert "they never set it aside.\nMemory of seat-sa.\n" in system  # its own (#106)


@pytest.mark.asyncio
async def test_a_fill_is_recorded_and_streamed_beside_the_text(
    llm: dict[str, Any], monkeypatch: pytest.MonkeyPatch, example_form: None,
) -> None:
    recorded: list[tuple[fills.FillScope, dict[str, Any]]] = []

    def record(turn: fills.FillScope, kept: dict[str, Any]) -> str:
        recorded.append((turn, kept))
        return "fill-1"

    monkeypatch.setattr(fills, "record", record)
    llm["llm"] = ScriptedLlm(("fill_form", {"fields": {
        "labour_hours": {"value": 1.5, "source": "the labour list"},
        "notes": {"value": "front brakes", "source": "your message"},
        "discount": {"value": "50%"}}}), "I filled the labour hours.")
    handler = SdkChatHandler(Settings(fabric_strategy="per-user"))
    said = await _said(handler, "Fill it", _screen(FakeAdapter(), _FORM, "example_estimate"),
                       user="u1")

    assert "fill_form" in llm["llm"].seen_tools[0]  # always on with a form open
    assert "Filling the open form: Estimate" in llm["llm"].seen_systems[0]
    turn = llm["llm"].seen_messages[0][-1]["content"]
    assert turn.startswith('On the form "Estimate" (example_estimate).')  # recall starts here
    [event] = [c for c in said if isinstance(c, StreamEvent) and c.type == "fill"]
    assert event == StreamEvent("fill", {"fill_id": "fill-1", "form_id": "example_estimate",
                                         "fields": {"labour_hours": {
                                             "value": 1.5, "source": "the labour list"}}})
    assert said.index(event) < len(said) - 1  # before the reply ends
    [(turn, kept)] = recorded
    assert (turn.seat_id, turn.requested_by, turn.form.id) == ("seat-sa", "u1",
                                                               "example_estimate")
    assert list(kept) == ["labour_hours"]  # the typed note and the unknown field dropped
    told = str(llm["llm"].seen_messages[-1][-1])
    assert fills.TYPED in told and fills.NOT_ON_FORM in told
    assert sorted(handler._sessions) == ["screen:seat-sa:u1:example_estimate"]


# ── Forms declare their tools (CRADLE-DECISIONS.md #101) ────────────


def read_purchase_order(principal: Principal, order_id: str) -> dict[str, Any]:
    return {}


_READ_PO = CustomTool("read_purchase_order", "Read a purchase order.", read_purchase_order)


@pytest.mark.asyncio
async def test_a_form_turn_is_offered_only_the_forms_tools_it_holds(
    llm: dict[str, Any], example_form: None,
) -> None:
    llm["llm"] = ScriptedLlm(("match_invoice", {"invoice_id": "4471", "purchase_order": "9"}),
                             ("read_invoice", {"invoice_id": "4471"}), "Filled from 4471.")
    adapter = FakeAdapter(tools_offered=[_READ, _MATCH])  # it holds no purchase-order read
    handler = SdkChatHandler(Settings(fabric_strategy="per-user"))
    await _say(handler, "Fill it", _screen(adapter, _FORM, "example_estimate"))

    offered = llm["llm"].seen_tools[0]
    assert {"read_invoice", "fill_form"} <= set(offered)
    assert "## What people changed in this form's fills" in llm["llm"].seen_systems[0]
    assert not {"match_invoice", "read_purchase_order", "discover_more_tools"} & set(offered)
    assert [(name, args) for _, name, args in adapter.calls] == [
        ("read_invoice", {"invoice_id": "4471"})]  # the other form's tool never ran
    [(acting, _, _)] = adapter.calls  # for the person asking, never more than they may (#104)
    assert (acting.id, acting.on_behalf_of) == ("agent-sa", "u1")

    adapter.tools_offered.append(_READ_PO)  # delegated since: a new session has it too
    await _say(handler, "again", _screen(adapter, _FORM, "example_estimate"))
    assert "read_purchase_order" in llm["llm"].seen_tools[-1]


@pytest.mark.asyncio
async def test_a_call_outside_the_forms_tools_is_refused_before_the_gate(
    llm: dict[str, Any], example_form: None,
) -> None:
    adapter = FakeAdapter(tools_offered=[_READ, _MATCH])
    handler = SdkChatHandler(Settings(fabric_strategy="per-user"))
    await _say(handler, "hi", _screen(adapter, _FORM, "example_estimate"))
    [(_, acting)] = handler._sessions.values()
    assert acting is not None
    refused = acting.call("match_invoice", {"invoice_id": "4471", "purchase_order": "9"})
    assert (refused.ok, refused.error) == (False, "not_permitted")
    assert adapter.calls == []


@pytest.mark.asyncio
async def test_a_form_not_declared_or_not_allowed_is_help_only(
    llm: dict[str, Any], example_form: None,
) -> None:
    llm["llm"] = ScriptedLlm("Open Estimates from your menu.")
    adapter = FakeAdapter(tools_offered=[_READ])
    handler = SdkChatHandler(Settings(fabric_strategy="per-user"))
    # The screen names the form, but screen_target found it undeclared or not theirs.
    await _say(handler, "Fill it", _screen(adapter, _FORM, form_id=None))
    offered, system = llm["llm"].seen_tools[0], llm["llm"].seen_systems[0]
    assert not {"fill_form", "read_invoice", "discover_more_tools"} & set(offered)
    assert "## Helping" in system and "Link only to screens in the screen's `menu`" in system
    assert "look it up in this system's manual first" in system
    assert "Filling the open form" not in system
    turn = llm["llm"].seen_messages[0][-1]["content"]
    assert turn.startswith(DATA_LINE)



@pytest.mark.asyncio
async def test_a_seat_that_knows_documents_can_search_them_in_every_chat(
    llm: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    from agent.runtime import document_tools
    from agent.runtime.document_tools import ReadDocument, Scope, SearchDocuments

    asked: list[str] = []

    async def for_seat(seat_id: str, embedder: Any) -> list[Any]:
        asked.append(seat_id)
        scope = Scope(["docs/manual/parts.md"], None)
        return [SearchDocuments(scope), ReadDocument(scope)]

    monkeypatch.setattr(document_tools, "for_seat", for_seat)
    llm["llm"] = ScriptedLlm("Done.", "Done.", "Done.")
    handler = SdkChatHandler(Settings(fabric_strategy="per-user"))
    await _say(handler, "Hello", _target(FakeAdapter(tools_offered=[_READ])))
    await _say(handler, "Again", _target(FakeAdapter(tools_offered=[_READ])))
    await _say(handler, "How do I order?", _screen(FakeAdapter(tools_offered=[])))
    seat, again, screen = llm["llm"].seen_tools[:3]
    assert {"search_documents", "read_document"} <= set(seat) & set(screen)
    assert set(seat) == set(again) and asked == ["seat-1", "seat-1", "seat-sa"]
    assert len(handler._sessions) == 2  # the same tools: the seat's session was kept


# ── AG-UI threads and refusals (CRADLE-DECISIONS.md #112) ───────────


def test_a_thread_is_scoped_to_the_person_and_the_agent() -> None:
    from agent.chat import ChatRun
    from agent.runtime.chat_handler import _history_key

    thread = ChatRun("shared-thread", "run-1")
    seat = _target(FakeAdapter())
    assert _history_key("u1", seat, thread) == "u1:seat-1:shared-thread"
    assert _history_key("u2", seat, thread) == "u2:seat-1:shared-thread"
    assert _history_key("u1", None, thread) == "u1:shared-thread"
    # The legacy stream keeps one ongoing conversation per person and agent.
    assert _history_key("u1", seat, None) == "u1:seat-1"
    assert _history_key(None, None, None) == "default"


@pytest.mark.asyncio
async def test_a_chat_run_records_its_agui_thread_and_run(
    llm: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    from agent.chat import ChatRun
    from agent.seats import runs

    started: list[runs.RunStart] = []
    real_start = runs.start

    def start(run: runs.RunStart) -> runs.RunMeter:
        started.append(run)
        return real_start(run)

    monkeypatch.setattr(runs, "start", start)
    llm["llm"] = ScriptedLlm("a")
    handler = SdkChatHandler(Settings(fabric_strategy="per-user"))
    said = [c async for c in handler.respond("hi", "u1", _target(FakeAdapter()),
                                             ChatRun("thread-9", "run-9"))]
    assert "".join(c for c in said if isinstance(c, str)) == "a"
    assert [(r.agui_thread_id, r.agui_run_id) for r in started] == [("thread-9", "run-9")]


@pytest.mark.asyncio
async def test_a_turn_that_cannot_go_on_says_why_as_a_refusal(
    llm: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    from agent.chat import Refusal

    handler = SdkChatHandler(Settings(fabric_strategy="per-user"))
    [unavailable] = await _said(handler, "hi", _target(FakeAdapter(unavailable=True)))
    assert isinstance(unavailable, Refusal)
    assert unavailable.code == "unavailable"

    async def hangs(*_args: Any) -> Any:
        raise TimeoutError

    monkeypatch.setattr(chat_mod, "open_session", hangs)
    [timed_out] = await _said(SdkChatHandler(Settings(fabric_strategy="per-user")), "hi")
    assert isinstance(timed_out, Refusal)
    assert (timed_out.code, timed_out) == ("timeout", session_mod.TIMED_OUT)


@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.asyncio
async def test_a_tool_streams_by_name_and_never_its_data(
    llm: dict[str, Any], streaming: bool,
) -> None:
    from collections.abc import AsyncIterator

    from ag_ui.encoder import EventEncoder

    from agent.agui.events import run_events
    from agent.chat import ChatRun
    from tests.agui.verify import decode, text_of, tool_calls, verify

    llm["llm"] = ScriptedLlm(("read_invoice", {"invoice_id": "IBAN-SECRET-9"}), "It is open.")
    adapter = FakeAdapter(tools_offered=[_READ])  # its result echoes the arguments
    handler = SdkChatHandler(Settings(fabric_strategy="per-user", enable_streaming=streaming))
    said = await _said(handler, "Is it open?", _target(adapter))
    assert [(c.type, c.body["name"]) for c in said if isinstance(c, StreamEvent)] == [
        ("tool_started", "read_invoice"), ("tool_ended", "read_invoice")]
    assert adapter.calls  # the tool really ran, with the secret

    async def replay() -> AsyncIterator[str | StreamEvent]:
        for chunk in said:
            yield chunk

    encoder = EventEncoder()
    wire = "".join([encoder.encode(e) async for e in run_events(replay(), ChatRun("t", "r"))])
    assert "IBAN-SECRET-9" not in wire
    events = decode(wire)
    verify(events)
    assert [e["toolCallName"] for e in tool_calls(events, "START")] == ["read_invoice"]
    assert text_of(events).strip() == "It is open."
