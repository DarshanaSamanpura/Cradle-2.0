import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { axe } from "jest-axe";
import type { ReactNode } from "react";
import { MemoryField } from "../src/components/MemoryField";
import { ProposalCard } from "../src/components/ProposalCard";
import { applyProposals } from "../src/lib/setup";
import { useAuth } from "../src/store/auth";
import type { MemoryInstructions, SetupProposal } from "../src/types/org";

const mockFetch = vi.fn();
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const sent = () => mockFetch.mock.calls.map((call) => {
  const [path, init] = call as [string, RequestInit];
  return `${init.method ?? "GET"} ${path}${init.body ? " " + String(init.body) : ""}`;
});

const draft = {
  remember: "Which suppliers answer fast.", never_remember: "Prices — read them from the records.",
  link_to: "Link a supplier's habits to the supplier.", look_first: "Before ordering, recall the supplier.",
  links: ["supplier"], missing: ["warranty"],
};
const proposal: SetupProposal = { kind: "memory", ...draft, look_first: "" };

/** Answers the setup-assistant probe, then whatever `routes` says for each path. */
function serve(installed: boolean, routes: Record<string, () => Response>): void {
  mockFetch.mockImplementation((path: string, init: RequestInit) => {
    if (path === "/api/org/setup-assistant") return Promise.resolve(json({ installed }));
    const route = routes[`${init.method ?? "GET"} ${path}`];
    return Promise.resolve(route ? route() : json({ detail: "not found" }, 404));
  });
}

function field(memory: MemoryInstructions | null, editable = true) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const Wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  return render(<MemoryField seatId="s1" memory={memory} editable={editable} />, { wrapper: Wrapper });
}

beforeEach(() => {
  globalThis.fetch = mockFetch as unknown as typeof fetch;
  mockFetch.mockReset();
  useAuth.setState({ token: "tok", userId: "u1", email: "a@b.com" });
});

describe("memory proposals", () => {
  it("apply through the seat's memory endpoint, after its job", async () => {
    mockFetch.mockImplementation(() => Promise.resolve(new Response(null, { status: 204 })));
    const result = await applyProposals("s1", [proposal, { kind: "describe", description: "Order parts." }], "tok");
    expect(result.failed).toBeNull();
    expect(sent()).toEqual([
      'PUT /api/org/agents/s1/description {"description":"Order parts."}',
      `PUT /api/org/agents/s1/memory ${JSON.stringify({
        remember: draft.remember, never_remember: draft.never_remember, link_to: draft.link_to, look_first: "" })}`,
    ]);
  });

  it("show the four parts under their headings, and what the system does not offer", () => {
    render(<ProposalCard proposal={proposal} />);
    for (const heading of ["Remember", "Never remember", "Link it to", "Look first"]) {
      expect(screen.getByText(heading)).toBeInTheDocument();
    }
    expect(screen.getByText(draft.never_remember)).toBeInTheDocument();
    expect(screen.getByText("Nothing agreed for this part.")).toBeInTheDocument();
    expect(screen.getByText(/link to warranty, which this system does not offer yet/)).toBeInTheDocument();
  });
});

describe("MemoryField", () => {
  it("says what the agent does until instructions are agreed", async () => {
    serve(true, {});
    const { container } = field(null);
    expect(screen.getByText(/No memory instructions are agreed yet/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    await screen.findByRole("button", { name: "Suggest" });
    expect(await axe(container)).toHaveNoViolations();
  });

  it("fills a suggestion in place, takes an edit, and saves only on Save", async () => {
    const user = userEvent.setup();
    serve(true, {
      "POST /api/org/agents/s1/memory/draft": () => json({ id: "s1", draft, text: "Here is a draft." }),
      "PUT /api/org/agents/s1/memory": () => json({ id: "s1", memory: { ...draft, links: undefined, missing: undefined } }),
    });
    field(null);
    await user.click(await screen.findByRole("button", { name: "Suggest" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Nothing is saved yet.");
    expect(screen.getByLabelText("Remember")).toHaveValue(draft.remember);
    expect(screen.getByText(/link to warranty/)).toBeInTheDocument();
    expect(sent().filter((c) => c.startsWith("PUT"))).toEqual([]);

    await user.clear(screen.getByLabelText("Look first"));
    await user.type(screen.getByLabelText("Look first"), "Recall the job's car.");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(sent().filter((c) => c.startsWith("PUT"))).toEqual([
      `PUT /api/org/agents/s1/memory ${JSON.stringify({
        remember: draft.remember, never_remember: draft.never_remember, link_to: draft.link_to,
        look_first: "Recall the job's car." })}`,
    ]));
  });

  it("says why when the assistant drafts nothing, and shows a refusal verbatim", async () => {
    const user = userEvent.setup();
    serve(true, {
      "POST /api/org/agents/s1/memory/draft": () => json({ id: "s1", draft: null, text: "Tell me its job first." }),
      "PUT /api/org/agents/s1/memory": () => json({ detail: "you do not manage this agent seat" }, 403),
    });
    field({ remember: "Fast suppliers.", never_remember: "", link_to: "", look_first: "" });
    expect(screen.queryByText(/No memory instructions are agreed yet/)).not.toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: "Suggest" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Tell me its job first.");
    expect(screen.getByLabelText("Remember")).toHaveValue("Fast suppliers.");
    await user.type(screen.getByLabelText("Never remember"), "Phone numbers.");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("you do not manage this agent seat")).toBeInTheDocument();
  });

  it("offers no Suggest without an assistant, and no buttons when not editable", async () => {
    serve(false, {});
    field(null);
    await waitFor(() => expect(mockFetch).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: "Suggest" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save" })).toBeInTheDocument();
    field({ remember: "x", never_remember: "", link_to: "", look_first: "" }, false);
    expect(screen.getAllByLabelText("Remember")[1]).toHaveAttribute("readonly");
    expect(screen.getAllByRole("button")).toHaveLength(1);
  });
});
