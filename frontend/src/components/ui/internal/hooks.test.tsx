import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { useClickOutside } from "./useClickOutside";
import { useEscapeKey } from "./useEscapeKey";

function ClickOutsideHarness({ onOutsideClick }: { onOutsideClick: () => void }) {
  const ref = React.useRef<HTMLDivElement>(null);
  useClickOutside(ref, onOutsideClick);
  return (
    <div>
      <div ref={ref} data-testid="inside">
        Inside
      </div>
      <div data-testid="outside">Outside</div>
    </div>
  );
}

function EscapeKeyHarness({ onEscape }: { onEscape: () => void }) {
  useEscapeKey(onEscape);
  return <div>Content</div>;
}

describe("useClickOutside", () => {
  it("calls the handler when a pointerdown lands outside the ref", async () => {
    const onOutsideClick = vi.fn();
    render(<ClickOutsideHarness onOutsideClick={onOutsideClick} />);
    await userEvent.pointer({ keys: "[MouseLeft]", target: screen.getByTestId("outside") });
    expect(onOutsideClick).toHaveBeenCalledTimes(1);
  });

  it("does not call the handler when a pointerdown lands inside the ref", async () => {
    const onOutsideClick = vi.fn();
    render(<ClickOutsideHarness onOutsideClick={onOutsideClick} />);
    await userEvent.pointer({ keys: "[MouseLeft]", target: screen.getByTestId("inside") });
    expect(onOutsideClick).not.toHaveBeenCalled();
  });
});

describe("useEscapeKey", () => {
  it("calls the handler when Escape is pressed", async () => {
    const onEscape = vi.fn();
    render(<EscapeKeyHarness onEscape={onEscape} />);
    await userEvent.keyboard("{Escape}");
    expect(onEscape).toHaveBeenCalledTimes(1);
  });

  it("does not call the handler for other keys", async () => {
    const onEscape = vi.fn();
    render(<EscapeKeyHarness onEscape={onEscape} />);
    await userEvent.keyboard("{Enter}");
    expect(onEscape).not.toHaveBeenCalled();
  });
});
