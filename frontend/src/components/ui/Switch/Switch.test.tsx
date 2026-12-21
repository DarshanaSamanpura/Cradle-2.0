import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axe } from "jest-axe";
import { describe, expect, it } from "vitest";
import { Switch } from "./Switch";

describe("Switch", () => {
  it("has no accessibility violations", async () => {
    const { container } = render(<Switch aria-label="Enable notifications" />);
    expect(await axe(container)).toHaveNoViolations();
  });

  it("forwards ref to the root input element", () => {
    const ref = React.createRef<HTMLInputElement>();
    render(<Switch ref={ref} aria-label="Enable notifications" />);
    expect(ref.current).toBeInstanceOf(HTMLInputElement);
  });

  it("exposes a switch role", () => {
    render(<Switch aria-label="Enable notifications" />);
    expect(screen.getByRole("switch", { name: "Enable notifications" })).toBeInTheDocument();
  });

  it("toggles when clicked", async () => {
    render(<Switch aria-label="Enable notifications" />);
    const toggle = screen.getByRole("switch", { name: "Enable notifications" });
    expect(toggle).not.toBeChecked();
    await userEvent.click(toggle);
    expect(toggle).toBeChecked();
  });

  it("respects the disabled attribute", () => {
    render(<Switch aria-label="Enable notifications" disabled />);
    expect(screen.getByRole("switch", { name: "Enable notifications" })).toBeDisabled();
  });
});
