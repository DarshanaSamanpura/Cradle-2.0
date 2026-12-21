import { describe, expect, it } from "vitest";
import { act, render, renderHook, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { axe } from "jest-axe";
import { usePinnedProposal } from "../src/lib/inbox";
import { ProposalCard } from "../src/components/ProposalCard";
import { CaseRef } from "../src/components/CaseRef";
import type { Item, Proposal } from "../src/types/inbox";
import type { SetupProposal } from "../src/types/org";

const proposal = (version: number): Proposal => ({
  version, capability: "payment_run:prepare", arguments: { total: 1000 * version }, executable: true,
  reasons: null, proposed_by: "agent-1", created_at: "2026-10-05T10:00:00Z",
});
const item = (id: string, versions: number): Item => ({
  id, kind: "beyond_limits", title: "t", case_ref: null, state: "open", deadline: "", created_at: "",
  raised_by_seat: "AP Payment Preparation", raised_by_seat_id: "s1", addressed_to: "AP Accountant",
  addressed_to_id: "ap", version: versions, times_raised: 1, topic: null,
  proposals: Array.from({ length: versions }, (_, i) => proposal(i + 1)),
  messages: [], executions: [], what_the_agent_did: [],
});

describe("usePinnedProposal", () => {
  it("keeps the version first seen when the agent revises, until the person moves", () => {
    const { result, rerender } = renderHook(({ it: i }) => usePinnedProposal(i), { initialProps: { it: item("a", 2) } });
    expect(result.current.shown?.version).toBe(2);
    rerender({ it: item("a", 3) });                       // the poll brought version 3
    expect([result.current.shown?.version, result.current.latest?.version, result.current.revised]).toEqual([2, 3, true]);
    act(() => result.current.showLatest());
    expect([result.current.shown?.version, result.current.revised]).toEqual([3, false]);
  });

  it("starts again on another item, and has nothing to show without proposals", () => {
    const { result, rerender } = renderHook(({ it: i }) => usePinnedProposal(i), { initialProps: { it: item("a", 2) } });
    rerender({ it: item("b", 1) });
    expect([result.current.shown?.version, result.current.revised]).toEqual([1, false]);
    rerender({ it: item("c", 0) });
    expect([result.current.shown, result.current.revised]).toEqual([null, false]);
  });
});

describe("ProposalCard", () => {
  const words = (k: string) => ({ "supplier_message:send": "email suppliers", "invoice:read": "read invoices" }[k] ?? k);
  const cases: [SetupProposal, RegExp][] = [
    [{ kind: "delegate", capabilities: ["invoice:read", "supplier_message:send"] }, /May now: read invoices, email suppliers/],
    [{ kind: "revoke", capabilities: ["invoice:read"] }, /May no longer: read invoices/],
    [{ kind: "limit", capability: "supplier_message:send", condition: null, description: null }, /No limit on email suppliers/],
    [{ kind: "ask_first", capability: "supplier_message:send", ask: true }, /Asks you before each: email suppliers/],
    [{ kind: "ask_first", capability: "supplier_message:send", ask: false }, /Goes ahead without asking/],
    [{ kind: "unsubscribe", event_key: "invoice.match.succeeded" }, /No longer starts on its own: an invoice is matched/],
    [{ kind: "budget", metric: "messages_sent", period: "month", cap: 400, warn_at: 0.8 }, /Budget: 400 messages_sent a month; warns you at 80%/],
    [{ kind: "budget", metric: "messages_sent", period: "week", cap: null, warn_at: 0.8 }, /No weekly budget for messages_sent/],
    [{ kind: "deadline", hours: 48 }, /go up after 48 hours/],
  ];
  it.each(cases)("says %o in plain words", (p, text) => {
    render(<ProposalCard proposal={p} capabilityWords={words} eventWords={{ "invoice.match.succeeded": "an invoice is matched" }} />);
    expect(document.body.textContent).toMatch(text);
  });

  it("shows a limit and a filter through RuleText, sentence first", () => {
    render(<>
      <ProposalCard proposal={{ kind: "limit", capability: "x:y", condition: "args.total <= 5", description: "Up to 5" }} />
      <ProposalCard proposal={{ kind: "subscribe", event_key: "a.b.succeeded", filter: "body.n > 1", filter_description: "More than one", pile: "a:waiting", stuck_after_hours: 24 }} />
    </>);
    expect(screen.getByText("Up to 5")).toBeVisible();
    expect(screen.getByText("More than one")).toBeVisible();
    expect(screen.getAllByText("The rule that runs")).toHaveLength(2);
    expect(document.body.textContent).toMatch(/Starts work on its own: a.b.succeeded/);
    expect(document.body.textContent).toMatch(/tells you after 24 h/);
  });

  it("shows a new job description in full, as the agent will read it", () => {
    render(<ProposalCard proposal={{ kind: "describe", description: "Order parts.\nAsk before sending." }} />);
    expect(document.body.textContent).toMatch(/Its job, from now on:/);
    expect(document.body.textContent).toMatch(/Order parts.\nAsk before sending./);
  });

  it("has no a11y violations", async () => {
    const { container } = render(<ProposalCard proposal={{ kind: "deadline", hours: 8 }} />);
    expect(await axe(container)).toHaveNoViolations();
  });
});

describe("CaseRef linked", () => {
  it("shows a readable reference without a link for someone who cannot open cases", () => {
    render(<MemoryRouter><CaseRef caseRef="invoice:4471" linked={false} /></MemoryRouter>);
    expect(screen.getByText("invoice:4471")).toBeInTheDocument();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });

  it("keeps a hidden record muted either way", () => {
    render(<MemoryRouter><CaseRef caseRef="supplier:(not visible to you)" linked={false} /></MemoryRouter>);
    expect(screen.getByTitle("A record you cannot read")).toBeInTheDocument();
  });
});
