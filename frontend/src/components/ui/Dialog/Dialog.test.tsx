import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axe } from "jest-axe";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "./Dialog";

// jsdom does not implement HTMLDialogElement.showModal()/close() — polyfill
// them so <dialog> behaves like a real browser for these tests.
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.open = false;
    this.dispatchEvent(new Event("close"));
  };
});

afterEach(() => {
  vi.restoreAllMocks();
});

function Fixture({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogHeader>
        <DialogTitle>Delete agent</DialogTitle>
        <DialogDescription>This cannot be undone.</DialogDescription>
      </DialogHeader>
      <DialogFooter>
        <button onClick={() => onOpenChange(false)}>Cancel</button>
      </DialogFooter>
    </Dialog>
  );
}

describe("Dialog", () => {
  it("has no accessibility violations when open", async () => {
    const { container } = render(<Fixture open onOpenChange={() => {}} />);
    expect(await axe(container)).toHaveNoViolations();
  });

  it("calls showModal when opened", () => {
    const spy = vi.spyOn(HTMLDialogElement.prototype, "showModal");
    render(<Fixture open onOpenChange={() => {}} />);
    expect(spy).toHaveBeenCalled();
  });

  it("calls onOpenChange(false) when the Cancel button is clicked", async () => {
    const onOpenChange = vi.fn();
    render(<Fixture open onOpenChange={onOpenChange} />);
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("renders its title and description", () => {
    render(<Fixture open onOpenChange={() => {}} />);
    expect(screen.getByText("Delete agent")).toBeInTheDocument();
    expect(screen.getByText("This cannot be undone.")).toBeInTheDocument();
  });
});
