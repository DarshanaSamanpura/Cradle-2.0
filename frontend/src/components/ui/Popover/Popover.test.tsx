import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axe } from "jest-axe";
import { describe, expect, it, vi } from "vitest";
import { Popover } from "./Popover";

function Fixture() {
  const [open, setOpen] = React.useState(true);
  return (
    <Popover
      open={open}
      onOpenChange={setOpen}
      trigger={<button onClick={() => setOpen((o) => !o)}>Toggle</button>}
    >
      <p>Popover content</p>
    </Popover>
  );
}

describe("Popover", () => {
  it("has no accessibility violations when open", async () => {
    const { container } = render(<Fixture />);
    expect(await axe(container)).toHaveNoViolations();
  });

  it("renders nothing extra when closed", () => {
    render(
      <Popover open={false} onOpenChange={() => {}} trigger={<button>Toggle</button>}>
        <p>Popover content</p>
      </Popover>
    );
    expect(screen.queryByText("Popover content")).not.toBeInTheDocument();
  });

  it("calls onOpenChange(false) when clicking outside", async () => {
    const onOpenChange = vi.fn();
    render(
      <div>
        <Popover open onOpenChange={onOpenChange} trigger={<button>Toggle</button>}>
          <p>Popover content</p>
        </Popover>
        <div data-testid="outside">Outside</div>
      </div>
    );
    await userEvent.click(screen.getByTestId("outside"));
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("calls onOpenChange(false) when Escape is pressed", async () => {
    const onOpenChange = vi.fn();
    render(
      <Popover open onOpenChange={onOpenChange} trigger={<button>Toggle</button>}>
        <p>Popover content</p>
      </Popover>
    );
    await userEvent.keyboard("{Escape}");
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });
});
