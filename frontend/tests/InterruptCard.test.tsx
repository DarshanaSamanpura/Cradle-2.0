// What an agent is waiting on, answered in the chat (CRADLE-DECISIONS.md #113).

import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axe } from "jest-axe";
import { InterruptCard } from "../src/components/InterruptCard";
import type { Interrupt } from "../src/types/agui";
import { APPROVAL } from "./agui-stream";

const QUESTION: Interrupt = {
  id: "item-2", reason: "input_required", message: "Which run?\n\nRun 41 or run 42?",
  expiresAt: "2999-01-01T00:00:00Z", metadata: { kind: "question" },
};

describe("InterruptCard", () => {
  it("shows the exact call an approval is for, and is accessible", async () => {
    const { container } = render(
      <InterruptCard interrupt={APPROVAL as unknown as Interrupt} answer={null}
        onAnswer={vi.fn()} />);
    expect(screen.getByText("example_payment_run:release")).toBeInTheDocument();
    expect(screen.getByText("RUN-42")).toBeInTheDocument();
    expect(await axe(container)).toHaveNoViolations();
  });

  it("rejecting and Later answer with the version shown", async () => {
    const onAnswer = vi.fn();
    render(<InterruptCard interrupt={APPROVAL as unknown as Interrupt} answer={null}
      onAnswer={onAnswer} />);
    await userEvent.click(screen.getByRole("button", { name: "Reject" }));
    await userEvent.click(screen.getByRole("button", { name: "Later" }));
    expect(onAnswer.mock.calls).toEqual([[{ decision: "reject", version: 2 }], ["later"]]);
  });

  it("a question is answered in words", async () => {
    const onAnswer = vi.fn();
    render(<InterruptCard interrupt={QUESTION} answer={null} onAnswer={onAnswer} />);
    expect(screen.getByRole("button", { name: "Answer" })).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Your answer"), " Run 42 ");
    await userEvent.click(screen.getByRole("button", { name: "Answer" }));
    expect(onAnswer).toHaveBeenCalledWith({ answer: "Run 42" });
  });

  it("once answered it says how, with nothing left to press", () => {
    render(<InterruptCard interrupt={QUESTION} answer={{ answer: "Run 42" }}
      onAnswer={vi.fn()} />);
    expect(screen.getByText("You answered: Run 42")).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("past its deadline it has moved up the chart", () => {
    render(<InterruptCard interrupt={{ ...QUESTION, expiresAt: "2000-01-01T00:00:00Z" }}
      answer={null} onAnswer={vi.fn()} />);
    expect(screen.getByText(/moved up the chart/)).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("a proposal too large to show is decided in the inbox, never approved here", async () => {
    const onAnswer = vi.fn();
    const big = { ...APPROVAL, metadata: { ...(APPROVAL.metadata as object), arguments: null,
      too_large: true } };
    render(<InterruptCard interrupt={big as unknown as Interrupt} answer={null}
      onAnswer={onAnswer} />);
    expect(screen.getByText(/too large to show here/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Later" }));
    expect(onAnswer).toHaveBeenCalledWith("later");
  });

  it("is not answerable while the agent works", () => {
    render(<InterruptCard interrupt={APPROVAL as unknown as Interrupt} answer={null} disabled
      onAnswer={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
  });
});
