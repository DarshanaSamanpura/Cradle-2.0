import React from "react";
import { render, screen } from "@testing-library/react";
import { axe } from "jest-axe";
import { describe, expect, it } from "vitest";
import { Label } from "./Label";

describe("Label", () => {
  it("has no accessibility violations", async () => {
    const { container } = render(
      <>
        <Label htmlFor="name">Name</Label>
        <input id="name" />
      </>
    );
    expect(await axe(container)).toHaveNoViolations();
  });

  it("forwards ref to the root label element", () => {
    const ref = React.createRef<HTMLLabelElement>();
    render(<Label ref={ref}>Name</Label>);
    expect(ref.current).toBeInstanceOf(HTMLLabelElement);
  });

  it("associates with a form control via htmlFor", () => {
    render(
      <>
        <Label htmlFor="name">Name</Label>
        <input id="name" />
      </>
    );
    expect(screen.getByLabelText("Name")).toBeInTheDocument();
  });
});
