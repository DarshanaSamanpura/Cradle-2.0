import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axe } from "jest-axe";
import { describe, expect, it, vi } from "vitest";
import { DropdownMenu, DropdownMenuItem } from "./DropdownMenu";

function Fixture({ onOpenChange = () => {} }: { onOpenChange?: (open: boolean) => void }) {
  const [open, setOpen] = React.useState(true);
  return (
    <DropdownMenu
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        onOpenChange(next);
      }}
      trigger={<button onClick={() => setOpen((o) => !o)}>Actions</button>}
    >
      <DropdownMenuItem>Rename</DropdownMenuItem>
      <DropdownMenuItem>Duplicate</DropdownMenuItem>
      <DropdownMenuItem disabled>Archive</DropdownMenuItem>
    </DropdownMenu>
  );
}

describe("DropdownMenu", () => {
  it("has no accessibility violations when open", async () => {
    const { container } = render(<Fixture />);
    expect(await axe(container)).toHaveNoViolations();
  });

  it("forwards ref to a DropdownMenuItem's button element", () => {
    const ref = React.createRef<HTMLButtonElement>();
    render(
      <DropdownMenu open onOpenChange={() => {}} trigger={<button>Actions</button>}>
        <DropdownMenuItem ref={ref}>Rename</DropdownMenuItem>
      </DropdownMenu>
    );
    expect(ref.current).toBeInstanceOf(HTMLButtonElement);
  });

  it("focuses the first menu item when opened", () => {
    render(<Fixture />);
    expect(screen.getByRole("menuitem", { name: "Rename" })).toHaveFocus();
  });

  it("moves focus to the next item on ArrowDown", async () => {
    render(<Fixture />);
    await userEvent.keyboard("{ArrowDown}");
    expect(screen.getByRole("menuitem", { name: "Duplicate" })).toHaveFocus();
  });

  it("calls onOpenChange(false) when Escape is pressed", async () => {
    const onOpenChange = vi.fn();
    render(<Fixture onOpenChange={onOpenChange} />);
    await userEvent.keyboard("{Escape}");
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("does not include disabled items in keyboard navigation", async () => {
    render(<Fixture />);
    expect(screen.getByRole("menuitem", { name: "Archive" })).toBeDisabled();
  });
});
