// The chat page over AG-UI (CRADLE-DECISIONS.md #112, #113), through the real
// @ag-ui/client against mocked server streams.

import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import Chat from "../src/pages/Chat";
import type { Health } from "../src/lib/api";
import { useAuth } from "../src/store/auth";
import { APPROVAL, asked, json, run, say, tool, waiting } from "./agui-stream";

const mockFetch = vi.fn();

const HEALTH: Health = {
  status: "ok",
  agent: "Acorn",
  hostname: "behaviol.misc.acorn",
  version: "0.1.0",
  languages: ["en"],
  fabric_strategy: "single",
};

beforeEach(() => {
  globalThis.fetch = mockFetch as unknown as typeof fetch;
  mockFetch.mockReset();
  useAuth.getState().clear();
});

function renderChat(health: Health = HEALTH) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <Chat health={health} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function send(text: string): Promise<void> {
  await userEvent.type(screen.getByLabelText("message"), text);
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
}

/** The runs the page posted, in order. */
function runs(): { url: string; init: RequestInit }[] {
  return mockFetch.mock.calls.filter(([url]) => String(url).startsWith("/api/agui/"))
    .map(([url, init]) => ({ url: String(url), init: init as RequestInit }));
}

describe("Chat", () => {
  it("renders the agent header and empty-state hint", () => {
    renderChat();
    expect(screen.getByText("Acorn")).toBeInTheDocument();
    expect(screen.getByText(/Say something to get started/i)).toBeInTheDocument();
  });

  it("talks to the single-user agent and shows its reply", async () => {
    mockFetch.mockImplementation((_url: string, init: RequestInit) =>
      Promise.resolve(run(init, ...say("a1", "Hello", " there"))));
    renderChat();
    await send("hello");
    expect(await screen.findByText("Hello there")).toBeInTheDocument();
    expect(screen.getByText("hello")).toBeInTheDocument();
    const [only] = runs();
    expect(only.url).toBe("/api/agui/agent");
    expect(asked(only.init).messages.map((m) => m.content)).toEqual(["hello"]);
    await waitFor(() => expect(screen.getByLabelText("message")).toBeEnabled());
  });

  it("keeps each turn's answer in its own bubble, in one thread", async () => {
    let turn = 0;
    mockFetch.mockImplementation((_url: string, init: RequestInit) => {
      turn += 1;
      return Promise.resolve(run(init, ...say(`a${turn}`, turn === 1 ? "First" : "Second")));
    });
    renderChat();
    await send("one");
    await screen.findByText("First");
    await waitFor(() => expect(screen.getByLabelText("message")).toBeEnabled());
    await send("two");
    expect(await screen.findByText("Second")).toBeInTheDocument();
    expect(screen.getByText("First")).toBeInTheDocument();
    const [first, second] = runs();
    expect(asked(first.init).threadId).toBe(asked(second.init).threadId);
    expect(asked(second.init).messages.map((m) => m.content)).toEqual(["two"]);
  });

  it("shows what the agent is doing while it works", async () => {
    let release: (r: Response) => void = () => undefined;
    mockFetch.mockImplementation(() => new Promise<Response>((r) => { release = r; }));
    renderChat();
    await send("look it up");
    expect(screen.getByLabelText("message")).toBeDisabled();
    const init = mockFetch.mock.calls[0][1] as RequestInit;
    release(run(init, { type: "TOOL_CALL_START", toolCallId: "c1",
      toolCallName: "search_documents", metadata: { status: "Searching documents" } },
    { type: "TOOL_CALL_END", toolCallId: "c1" }, ...say("a1", "Found it.")));
    expect(await screen.findByText("Found it.")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("status")).not.toBeInTheDocument());
  });

  it("a run that cannot go on shows the agent's words", async () => {
    mockFetch.mockImplementation((_url: string, init: RequestInit) => Promise.resolve(run(init,
      ...tool("c1", "read_invoice", "Read invoice"),
      { type: "RUN_ERROR", message: "Out of budget for today.", code: "budget" })));
    renderChat();
    await send("hi");
    expect(await screen.findByText("Out of budget for today.")).toBeInTheDocument();
    expect(screen.getByLabelText("message")).toBeEnabled();
  });

  it("shows sign-out control when authenticated", () => {
    useAuth.getState().setAuth({ token: "t", userId: "u", email: "a@b" });
    mockFetch.mockResolvedValue(json({ items: [], next_cursor: null }));
    renderChat({ ...HEALTH, fabric_strategy: "per-user" });
    expect(screen.getByText("a@b")).toBeInTheDocument();
    expect(screen.getByLabelText(/sign out/i)).toBeInTheDocument();
  });
});

describe("Chat with an organization", () => {
  const SEATS = { items: [{ id: "s1", title: "AP Payment Preparation" },
    { id: "s2", title: "AP Chasing" }], next_cursor: null };
  /** What the person may do — without `buddy:chat` unless given. */
  const may = (...capabilities: string[]): Response =>
    json({ capabilities, denied_columns: {}, row_filters: {} });

  beforeEach(() => useAuth.getState().setAuth({ token: "tok", userId: "u1", email: "a@b" }));

  it("says so when the person has no agent to chat with", async () => {
    mockFetch.mockImplementation((url: string) => Promise.resolve(
      url === "/api/me/entitlements" ? may() : json({ items: [], next_cursor: null })));
    renderChat({ ...HEALTH, fabric_strategy: "per-user" });
    expect(await screen.findByText(/no agent to chat with yet/)).toBeInTheDocument();
    expect(screen.queryByLabelText("message")).not.toBeInTheDocument();
  });

  it("chats with the chosen agent seat", async () => {
    mockFetch.mockImplementation((url: string, init: RequestInit) => Promise.resolve(
      url === "/api/me/entitlements" ? may()
        : url.startsWith("/api/org/agents") ? json(SEATS) : run(init, ...say("a1", "On it."))));
    renderChat({ ...HEALTH, fabric_strategy: "per-user" });
    await userEvent.selectOptions(await screen.findByLabelText("agent"), "s2");
    await send("chase supplier 7");
    expect(await screen.findByText("On it.")).toBeInTheDocument();
    expect(runs()[0].url).toBe("/api/agui/seat/s2");
  });

  it("answers an approval in the chat, and the run goes on", async () => {
    let turn = 0;
    mockFetch.mockImplementation((url: string, init: RequestInit) => {
      if (url === "/api/me/entitlements") return Promise.resolve(may());
      if (url.startsWith("/api/org/agents")) return Promise.resolve(json(SEATS));
      turn += 1;
      return Promise.resolve(turn === 1
        ? run(init, ...say("a1", "It needs your approval."), waiting(init, APPROVAL))
        : run(init, ...say("a2", "Released.")));
    });
    renderChat({ ...HEALTH, fabric_strategy: "per-user" });
    await screen.findByLabelText("agent");
    await send("release run 42");

    const card = await screen.findByRole("region", { name: "Waiting for you" });
    expect(card).toHaveTextContent("Releasing a payment run needs approval");
    expect(card).toHaveTextContent("RUN-42");
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));

    expect(await screen.findByText("Released.")).toBeInTheDocument();
    expect(screen.getByText("You approved it.")).toBeInTheDocument();
    const second = asked(runs()[1].init);
    expect(second.messages).toEqual([]);
    expect(second.resume).toEqual([{ interruptId: "item-1", status: "resolved",
      payload: { decision: "approve", version: 2 } }]);
  });

  it("a new message answers the open card later", async () => {
    let turn = 0;
    mockFetch.mockImplementation((url: string, init: RequestInit) => {
      if (url === "/api/me/entitlements") return Promise.resolve(may());
      if (url.startsWith("/api/org/agents")) return Promise.resolve(json(SEATS));
      turn += 1;
      return Promise.resolve(turn === 1 ? run(init, waiting(init, APPROVAL))
        : run(init, ...say("a2", "Fine, it waits.")));
    });
    renderChat({ ...HEALTH, fabric_strategy: "per-user" });
    await screen.findByLabelText("agent");
    await send("release run 42");
    await screen.findByRole("region", { name: "Waiting for you" });
    await waitFor(() => expect(screen.getByLabelText("message")).toBeEnabled());
    await send("something else");

    expect(await screen.findByText("Fine, it waits.")).toBeInTheDocument();
    expect(screen.getByText("Later — it waits in your inbox.")).toBeInTheDocument();
    const second = asked(runs()[1].init);
    expect(second.messages.map((m) => m.content)).toEqual(["something else"]);
    expect(second.resume).toEqual([{ interruptId: "item-1", status: "cancelled" }]);
  });

  it("a seat it may not talk to is refused in the server's words", async () => {
    mockFetch.mockImplementation((url: string) => Promise.resolve(
      url === "/api/me/entitlements" ? may()
        : url.startsWith("/api/org/agents") ? json(SEATS)
          : json({ detail: "you do not manage this agent seat" }, 403)));
    renderChat({ ...HEALTH, fabric_strategy: "per-user" });
    await screen.findByLabelText("agent");
    await send("hi");
    expect(await screen.findByText(/you do not manage this agent seat/)).toBeInTheDocument();
  });

  it("talks to the person's own buddy by default, the seats still there to choose", async () => {
    mockFetch.mockImplementation((url: string, init: RequestInit) => Promise.resolve(
      url === "/api/me/entitlements" ? may("buddy:chat")
        : url.startsWith("/api/org/agents") ? json(SEATS) : run(init, ...say("a1", "Hi Alice."))));
    renderChat({ ...HEALTH, fabric_strategy: "per-user" });
    const picker = await screen.findByLabelText("agent");
    expect(picker).toHaveValue("buddy");
    expect(screen.getByRole("option", { name: "Your assistant" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "AP Chasing" })).toBeInTheDocument();
    await send("hello");
    expect(await screen.findByText("Hi Alice.")).toBeInTheDocument();
    expect(runs()[0].url).toBe("/api/agui/buddy");
  });

  it("someone with no buddy is told so in the server's words", async () => {
    mockFetch.mockImplementation((url: string) => Promise.resolve(
      url === "/api/me/entitlements" ? may("buddy:chat")
        : url.startsWith("/api/org/agents") ? json({ items: [], next_cursor: null })
          : json({ detail: "You don't have an assistant yet — ask your administrator.",
                   code: "no_buddy" }, 409)));
    renderChat({ ...HEALTH, fabric_strategy: "per-user" });
    await screen.findByLabelText("agent");
    await send("hi");
    expect(await screen.findByText(/ask your administrator/)).toBeInTheDocument();
  });
});
