import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axe } from "jest-axe";
import type { ReactElement } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AssistantPanel } from "../src/components/AssistantPanel";
import { ScreenProvider } from "../src/components/ScreenProvider";
import { FILLED_CLASS, useFillableForm, useScreenDescription } from "../src/lib/screen";
import { useAuth } from "../src/store/auth";
import { asked, fill, json, run, say, subagent } from "./agui-stream";

const mockFetch = vi.fn();
const SCREEN_RUN = "/api/agui/screen";
const BUDDY_RUN = "/api/agui/buddy";
/** What the person may do, as `/api/me/entitlements` says — set per test. */
let held: string[] = [];

/** The Screen Assistant's run, filling the form when `withFill`. */
const answer = (withFill: boolean) => (path: string, init: RequestInit): Promise<Response> =>
  Promise.resolve(path === SCREEN_RUN ? run(init, ...(withFill ? fill(FILL) : [])) : json({}));

const FILL = {
  fill_id: "f1",
  form_id: "example_estimate",
  fields: {
    labour_hours: { value: 1.5, source: "the labour list" },
    price: { value: 120, source: "the stock list" },
  },
};

const FIELDS = [
  { name: "labour_hours", label: "Labour hours" },
  { name: "notes", label: "Notes" },
  { name: "price", label: "Price" },
];

function EstimateForm(): ReactElement {
  useScreenDescription({ page: "/estimates/12", menu: [{ label: "Estimates", path: "/estimates" }] });
  const form = useFillableForm("example_estimate", FIELDS,
    { title: "Estimate", initial: { price: 99 } });
  return (
    <form aria-label="Estimate">
      {FIELDS.map((f) => (
        <input key={f.name} aria-label={f.label} value={String(form.values[f.name] ?? "")}
          className={form.isFilled(f.name) ? FILLED_CLASS : ""}
          onChange={(e) => form.setValue(f.name, e.target.value)} />
      ))}
      <output aria-label="fill id">{form.fillId ?? ""}</output>
    </form>
  );
}

function Screen({ withForm = true }: { withForm?: boolean }): ReactElement {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <ScreenProvider>
        {withForm && <EstimateForm />}
        <AssistantPanel defaultOpen />
      </ScreenProvider>
    </QueryClientProvider>
  );
}

async function ask(text: string): Promise<void> {
  await userEvent.type(screen.getByLabelText("Message to the assistant"), text);
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
}

/** What the panel sent: the person's message and the screen, from the AG-UI run. */
function sent(): { content: string; screen: Record<string, unknown> } {
  const [, init] = mockFetch.mock.calls.find(([path]) => path === SCREEN_RUN) as
    [string, RequestInit];
  const body = asked(init);
  const [context] = body.context;
  expect(context.description).toBe("cradle.screen");
  return { content: body.messages[body.messages.length - 1].content,
    screen: JSON.parse(context.value) as Record<string, unknown> };
}

beforeEach(() => {
  held = [];
  globalThis.fetch = ((path: string, init?: RequestInit) => (path === "/api/me/entitlements"
    ? Promise.resolve(json({ capabilities: held, denied_columns: {}, row_filters: {} }))
    : mockFetch(path, init))) as unknown as typeof fetch;
  mockFetch.mockReset();
  useAuth.setState({ token: "tok", userId: "u1", email: "a@b.com" });
});

describe("the Assistant panel and a fillable form", () => {
  it("fills the open form, tints only filled fields, keeps a typed one, and Undo restores",
    async () => {
      mockFetch.mockImplementation((path: string, init: RequestInit) => Promise.resolve(
        path === SCREEN_RUN ? run(init, ...fill(FILL))
          : json({ fill_id: "f1", undone_at: "2026-10-20T10:00:00Z" })));
      render(<Screen />);
      await userEvent.type(screen.getByLabelText("Notes"), "front brakes");
      await ask("Price this job");

      await waitFor(() => expect(screen.getByLabelText("Labour hours")).toHaveValue("1.5"));
      expect(screen.getByLabelText("Price")).toHaveValue("120");
      expect(screen.getByLabelText("Notes")).toHaveValue("front brakes");
      expect(screen.getByLabelText("Labour hours")).toHaveClass(FILLED_CLASS);
      expect(screen.getByLabelText("Notes")).not.toHaveClass(FILLED_CLASS);
      expect(screen.getByLabelText("fill id")).toHaveTextContent("f1");

      const note = screen.getByText(/I filled the form/).closest("div") as HTMLElement;
      expect(within(note).getByText(/Labour hours: 1.5/)).toBeInTheDocument();
      expect(within(note).getByText(/from the stock list/)).toBeInTheDocument();

      await userEvent.click(screen.getByRole("button", { name: "Undo fill" }));
      await waitFor(() => expect(screen.getByLabelText("Price")).toHaveValue("99"));
      expect(screen.getByLabelText("Labour hours")).toHaveValue("");
      expect(screen.getByLabelText("Notes")).toHaveValue("front brakes");
      expect(screen.getByLabelText("Price")).not.toHaveClass(FILLED_CLASS);
      expect(screen.getByText(/Undone/)).toBeInTheDocument();
      expect(mockFetch).toHaveBeenCalledWith("/api/screen/fills/f1/undo",
        expect.objectContaining({ method: "POST" }));
    });

  it("sends the screen with the message: the page, the menu, the form as rendered", async () => {
    mockFetch.mockImplementation(answer(false));
    render(<Screen />);
    await userEvent.type(screen.getByLabelText("Notes"), "brakes");
    await ask("What next?");
    await waitFor(() => expect(mockFetch).toHaveBeenCalled());
    expect(sent()).toEqual({
      content: "What next?",
      screen: {
        page: "/estimates/12",
        menu: [{ label: "Estimates", path: "/estimates" }],
        form: {
          id: "example_estimate",
          title: "Estimate",
          fields: [
            { name: "labour_hours", label: "Labour hours", value: null, typed_by_person: false },
            { name: "notes", label: "Notes", value: "brakes", typed_by_person: true },
            { name: "price", label: "Price", value: 99, typed_by_person: false },
          ],
        },
      },
    });
  });

  it("a field the person changes after a fill is theirs again", async () => {
    mockFetch.mockImplementation(answer(true));
    render(<Screen />);
    await ask("Price this job");
    await waitFor(() => expect(screen.getByLabelText("Price")).toHaveClass(FILLED_CLASS));
    await userEvent.type(screen.getByLabelText("Price"), "5");
    expect(screen.getByLabelText("Price")).not.toHaveClass(FILLED_CLASS);
    expect(screen.getByLabelText("Labour hours")).toHaveClass(FILLED_CLASS);
  });

  it("with no form open it offers help, and shows a refusal in the server's words", async () => {
    mockFetch.mockResolvedValue(json({
      detail: "The Screen Assistant isn't set up for your company. Forms work by hand.",
      code: "screen_assistant_not_set_up",
    }, 409));
    render(<Screen withForm={false} />);
    expect(screen.getByText("Ask how to do something here.")).toBeInTheDocument();
    await ask("How do I add a part?");
    expect(await screen.findByText(/isn't set up for your company/)).toBeInTheDocument();
    expect(sent().screen).toEqual({ page: window.location.pathname });
  });

  it("an undo the server refuses leaves the form as filled and says why", async () => {
    mockFetch.mockImplementation((path: string, init: RequestInit) => Promise.resolve(
      path === SCREEN_RUN ? run(init, ...fill(FILL))
        : json({ detail: "this fill was saved with the form; change the form instead",
          code: "fill_submitted" }, 409)));
    render(<Screen />);
    await ask("Price this job");
    await userEvent.click(await screen.findByRole("button", { name: "Undo fill" }));
    expect(await screen.findByText(/saved with the form/)).toBeInTheDocument();
    expect(screen.getByLabelText("Price")).toHaveValue("120");
  });

  it("is accessible with a fill shown", async () => {
    mockFetch.mockImplementation(answer(true));
    const { container } = render(<Screen />);
    await ask("Price this job");
    await screen.findByRole("button", { name: "Undo fill" });
    expect(await axe(container)).toHaveNoViolations();
  });

  it("the panel collapses", async () => {
    render(<Screen withForm={false} />);
    await userEvent.click(screen.getByRole("button", { name: "Hide" }));
    expect(screen.queryByLabelText("Message to the assistant")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Show" })).toHaveAttribute("aria-expanded", "false");
  });
});

describe("the Assistant panel with a buddy", () => {
  it("talks to the person's buddy, the Screen Assistant's answer and fill labelled as its",
    async () => {
      held = ["buddy:chat"];
      mockFetch.mockImplementation((path: string, init: RequestInit) => Promise.resolve(
        path === BUDDY_RUN ? run(init, ...subagent("sa-1", "Screen Assistant", "c-1",
          ...say("s1", "Done — check the hours."), ...fill(FILL)),
        ...say("b1", "Anything else?")) : json({})));
      render(<Screen />);
      await screen.findByText(/asks the Screen Assistant about this screen/);
      await ask("Price this job");

      expect(await screen.findByText("Done — check the hours.")).toBeInTheDocument();
      expect(screen.getByText("Screen Assistant")).toBeInTheDocument();
      expect(screen.getByText("Anything else?")).toBeInTheDocument();
      await waitFor(() => expect(screen.getByLabelText("Labour hours")).toHaveValue("1.5"));
      const [, init] = mockFetch.mock.calls.find(([path]) => path === BUDDY_RUN) as
        [string, RequestInit];
      const [context] = asked(init).context;
      expect(context.description).toBe("cradle.screen");
      expect(JSON.parse(context.value)).toMatchObject({ page: "/estimates/12" });
      expect(mockFetch.mock.calls.some(([path]) => path === SCREEN_RUN)).toBe(false);
    });

  it("without buddy:chat it talks to the Screen Assistant directly", async () => {
    mockFetch.mockImplementation(answer(false));
    render(<Screen />);
    await ask("hi");
    await waitFor(() => expect(mockFetch.mock.calls.some(([path]) => path === SCREEN_RUN))
      .toBe(true));
  });
});
