import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axe } from "jest-axe";
import { describe, expect, it, vi } from "vitest";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "./Accordion";

function Fixture(props: Partial<React.ComponentProps<typeof Accordion>>) {
  return (
    <Accordion type="single" {...props}>
      <AccordionItem value="a">
        <AccordionTrigger>Section A</AccordionTrigger>
        <AccordionContent>Content A</AccordionContent>
      </AccordionItem>
      <AccordionItem value="b">
        <AccordionTrigger>Section B</AccordionTrigger>
        <AccordionContent>Content B</AccordionContent>
      </AccordionItem>
    </Accordion>
  );
}

describe("Accordion", () => {
  it("has no accessibility violations", async () => {
    const { container } = render(<Fixture defaultValue="a" />);
    expect(await axe(container)).toHaveNoViolations();
  });

  it("forwards ref to the root div element", () => {
    const ref = React.createRef<HTMLDivElement>();
    render(<Fixture ref={ref} />);
    expect(ref.current).toBeInstanceOf(HTMLDivElement);
  });

  it("hides content by default", () => {
    render(<Fixture />);
    expect(screen.queryByText("Content A")).not.toBeInTheDocument();
  });

  it("opens a section's content when its trigger is clicked", async () => {
    render(<Fixture />);
    await userEvent.click(screen.getByRole("button", { name: "Section A" }));
    expect(screen.getByText("Content A")).toBeInTheDocument();
  });

  it("closes the previously open section in single mode", async () => {
    render(<Fixture defaultValue="a" />);
    expect(screen.getByText("Content A")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Section B" }));
    expect(screen.queryByText("Content A")).not.toBeInTheDocument();
    expect(screen.getByText("Content B")).toBeInTheDocument();
  });

  it("keeps multiple sections open in multiple mode", async () => {
    render(<Fixture type="multiple" />);
    await userEvent.click(screen.getByRole("button", { name: "Section A" }));
    await userEvent.click(screen.getByRole("button", { name: "Section B" }));
    expect(screen.getByText("Content A")).toBeInTheDocument();
    expect(screen.getByText("Content B")).toBeInTheDocument();
  });

  it("throws when AccordionTrigger is used outside an Accordion", () => {
    const spy = vi.spyOn(console, "error").mockImplementation(() => {});
    expect(() => render(<AccordionTrigger>Oops</AccordionTrigger>)).toThrow(
      "AccordionTrigger must be used within an AccordionItem inside an Accordion"
    );
    spy.mockRestore();
  });
});
