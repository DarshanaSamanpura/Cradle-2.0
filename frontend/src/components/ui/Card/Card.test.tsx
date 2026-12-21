import React from "react";
import { render, screen } from "@testing-library/react";
import { axe } from "jest-axe";
import { describe, expect, it } from "vitest";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "./Card";

function FullCard() {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Agent status</CardTitle>
        <CardDescription>Live connection health</CardDescription>
      </CardHeader>
      <CardContent>Connected</CardContent>
      <CardFooter>Last updated just now</CardFooter>
    </Card>
  );
}

describe("Card", () => {
  it("has no accessibility violations", async () => {
    const { container } = render(<FullCard />);
    expect(await axe(container)).toHaveNoViolations();
  });

  it("forwards ref to the root div element", () => {
    const ref = React.createRef<HTMLDivElement>();
    render(<Card ref={ref}>Content</Card>);
    expect(ref.current).toBeInstanceOf(HTMLDivElement);
  });

  it("renders header, content and footer together", () => {
    render(<FullCard />);
    expect(screen.getByText("Agent status")).toBeInTheDocument();
    expect(screen.getByText("Live connection health")).toBeInTheDocument();
    expect(screen.getByText("Connected")).toBeInTheDocument();
    expect(screen.getByText("Last updated just now")).toBeInTheDocument();
  });
});
