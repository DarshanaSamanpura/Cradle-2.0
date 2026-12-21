import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axe } from "jest-axe";
import { describe, expect, it } from "vitest";
import { Select } from "./Select";

function Fixture(props: React.ComponentProps<typeof Select>) {
  return (
    <Select aria-label="Fabric strategy" {...props}>
      <option value="shared">Shared</option>
      <option value="per-user">Per-user</option>
    </Select>
  );
}

describe("Select", () => {
  it("has no accessibility violations", async () => {
    const { container } = render(<Fixture />);
    expect(await axe(container)).toHaveNoViolations();
  });

  it("forwards ref to the root select element", () => {
    const ref = React.createRef<HTMLSelectElement>();
    render(<Fixture ref={ref} />);
    expect(ref.current).toBeInstanceOf(HTMLSelectElement);
  });

  it("selects an option", async () => {
    render(<Fixture />);
    const select = screen.getByRole("combobox", { name: "Fabric strategy" });
    await userEvent.selectOptions(select, "per-user");
    expect(select).toHaveValue("per-user");
  });

  it("marks itself invalid via aria-invalid when invalid is true", () => {
    render(<Fixture invalid />);
    expect(screen.getByRole("combobox", { name: "Fabric strategy" })).toHaveAttribute(
      "aria-invalid",
      "true"
    );
  });

  it("respects the disabled attribute", () => {
    render(<Fixture disabled />);
    expect(screen.getByRole("combobox", { name: "Fabric strategy" })).toBeDisabled();
  });
});
