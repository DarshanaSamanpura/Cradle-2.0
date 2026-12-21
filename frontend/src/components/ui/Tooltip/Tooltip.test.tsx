import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axe } from "jest-axe";
import { describe, expect, it } from "vitest";
import { Tooltip } from "./Tooltip";

function Fixture() {
  return (
    <Tooltip content="Restart the agent" delayMs={0}>
      <button>Restart</button>
    </Tooltip>
  );
}

describe("Tooltip", () => {
  it("has no accessibility violations while visible", async () => {
    const { container } = render(<Fixture />);
    await userEvent.hover(screen.getByRole("button", { name: "Restart" }));
    await screen.findByRole("tooltip");
    expect(await axe(container)).toHaveNoViolations();
  });

  it("shows the tooltip on hover", async () => {
    render(<Fixture />);
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
    await userEvent.hover(screen.getByRole("button", { name: "Restart" }));
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Restart the agent");
  });

  it("hides the tooltip on unhover", async () => {
    render(<Fixture />);
    const button = screen.getByRole("button", { name: "Restart" });
    await userEvent.hover(button);
    await screen.findByRole("tooltip");
    await userEvent.unhover(button);
    await waitFor(() => expect(screen.queryByRole("tooltip")).not.toBeInTheDocument());
  });

  it("shows the tooltip on focus and hides on blur", async () => {
    render(<Fixture />);
    const button = screen.getByRole("button", { name: "Restart" });
    fireEvent.focus(button);
    expect(await screen.findByRole("tooltip")).toBeInTheDocument();
    fireEvent.blur(button);
    await waitFor(() => expect(screen.queryByRole("tooltip")).not.toBeInTheDocument());
  });

  it("hides the tooltip when Escape is pressed", async () => {
    render(<Fixture />);
    await userEvent.hover(screen.getByRole("button", { name: "Restart" }));
    await screen.findByRole("tooltip");
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("tooltip")).not.toBeInTheDocument());
  });
});
