import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axe } from "jest-axe";
import { describe, expect, it, vi } from "vitest";
import { RadioGroup, RadioGroupItem } from "./RadioGroup";

function ControlledGroup() {
  const [value, setValue] = React.useState("a");
  return (
    <RadioGroup name="plan" value={value} onValueChange={setValue} aria-label="Plan">
      <label>
        <RadioGroupItem value="a" /> Starter
      </label>
      <label>
        <RadioGroupItem value="b" /> Pro
      </label>
    </RadioGroup>
  );
}

describe("RadioGroup", () => {
  it("has no accessibility violations", async () => {
    const { container } = render(<ControlledGroup />);
    expect(await axe(container)).toHaveNoViolations();
  });

  it("forwards ref to the root div element", () => {
    const ref = React.createRef<HTMLDivElement>();
    render(
      <RadioGroup ref={ref} name="plan">
        <RadioGroupItem value="a" />
      </RadioGroup>
    );
    expect(ref.current).toBeInstanceOf(HTMLDivElement);
  });

  it("forwards ref to a RadioGroupItem's input element", () => {
    const ref = React.createRef<HTMLInputElement>();
    render(
      <RadioGroup name="plan">
        <RadioGroupItem ref={ref} value="a" />
      </RadioGroup>
    );
    expect(ref.current).toBeInstanceOf(HTMLInputElement);
  });

  it("only allows one option to be checked at a time", async () => {
    render(<ControlledGroup />);
    const starter = screen.getByRole("radio", { name: "Starter" });
    const pro = screen.getByRole("radio", { name: "Pro" });
    expect(starter).toBeChecked();
    await userEvent.click(pro);
    expect(pro).toBeChecked();
    expect(starter).not.toBeChecked();
  });

  it("throws when RadioGroupItem is used outside a RadioGroup", () => {
    const spy = vi.spyOn(console, "error").mockImplementation(() => {});
    expect(() => render(<RadioGroupItem value="a" />)).toThrow(
      "RadioGroupItem must be used within a RadioGroup"
    );
    spy.mockRestore();
  });
});
