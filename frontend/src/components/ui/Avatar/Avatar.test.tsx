import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { axe } from "jest-axe";
import { describe, expect, it } from "vitest";
import { Avatar } from "./Avatar";

describe("Avatar", () => {
  it("has no accessibility violations", async () => {
    const { container } = render(<Avatar fallback="KP" alt="Kasun Perera" />);
    expect(await axe(container)).toHaveNoViolations();
  });

  it("forwards ref to the root span element", () => {
    const ref = React.createRef<HTMLSpanElement>();
    render(<Avatar ref={ref} fallback="KP" />);
    expect(ref.current).toBeInstanceOf(HTMLSpanElement);
  });

  it("renders the image when src is provided", () => {
    render(<Avatar src="/me.png" alt="Kasun Perera" fallback="KP" />);
    expect(screen.getByRole("img", { name: "Kasun Perera" })).toBeInTheDocument();
  });

  it("falls back to initials when there is no src", () => {
    render(<Avatar fallback="KP" alt="Kasun Perera" />);
    expect(screen.getByText("KP")).toBeInTheDocument();
  });

  it("falls back to initials when the image fails to load", () => {
    render(<Avatar src="/broken.png" alt="Kasun Perera" fallback="KP" />);
    fireEvent.error(screen.getByRole("img", { name: "Kasun Perera" }));
    expect(screen.getByText("KP")).toBeInTheDocument();
  });
});
