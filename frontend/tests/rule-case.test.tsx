import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { axe } from "jest-axe";
import { RuleText } from "../src/components/RuleText";
import { CaseRef } from "../src/components/CaseRef";

describe("RuleText", () => {
  it("shows the approved sentence, the expression only behind a disclosure", () => {
    render(<RuleText sentence="Runs of up to 25,000" expression="args.total <= 25000" />);
    expect(screen.getByText("Runs of up to 25,000")).toBeVisible();
    const code = screen.getByText("args.total <= 25000");
    expect(code.closest("details")).not.toHaveAttribute("open");
    expect(screen.getByText("The rule that runs").tagName).toBe("SUMMARY");
  });

  it("shows the empty wording when there is no rule", () => {
    render(<RuleText sentence={null} expression={null} empty="No limit" />);
    expect(screen.getByText("No limit")).toBeInTheDocument();
  });
});

describe("CaseRef", () => {
  it("links a case the viewer can read", () => {
    render(<MemoryRouter><CaseRef caseRef="invoice:4471" /></MemoryRouter>);
    expect(screen.getByRole("link", { name: "invoice:4471" })).toHaveAttribute(
      "href", "/process/cases/invoice%3A4471");
  });

  it("shows a record the viewer cannot read as it comes, and never as a link", () => {
    render(<MemoryRouter><CaseRef caseRef="supplier:(not visible to you)" /></MemoryRouter>);
    expect(screen.getByText("supplier:(not visible to you)")).toBeInTheDocument();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });

  it("has no a11y violations, with either kind", async () => {
    const { container } = render(<MemoryRouter>
      <RuleText sentence="Over 10,000" expression="body.total > 10000" />
      <CaseRef caseRef="invoice:4471" to={(r) => `/cases/${r}`} />
      <CaseRef caseRef="supplier:(not visible to you)" />
    </MemoryRouter>);
    expect(await axe(container)).toHaveNoViolations();
  });
});
