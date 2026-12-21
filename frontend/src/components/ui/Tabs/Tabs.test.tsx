import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axe } from "jest-axe";
import { describe, expect, it, vi } from "vitest";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "./Tabs";

function Fixture() {
  const [value, setValue] = React.useState("overview");
  return (
    <Tabs value={value} onValueChange={setValue}>
      <TabsList>
        <TabsTrigger value="overview">Overview</TabsTrigger>
        <TabsTrigger value="logs">Logs</TabsTrigger>
      </TabsList>
      <TabsContent value="overview">Overview panel</TabsContent>
      <TabsContent value="logs">Logs panel</TabsContent>
    </Tabs>
  );
}

describe("Tabs", () => {
  it("has no accessibility violations", async () => {
    const { container } = render(<Fixture />);
    expect(await axe(container)).toHaveNoViolations();
  });

  it("forwards ref to the root div element", () => {
    const ref = React.createRef<HTMLDivElement>();
    render(
      <Tabs ref={ref} value="overview" onValueChange={() => {}}>
        <TabsList>
          <TabsTrigger value="overview">Overview</TabsTrigger>
        </TabsList>
        <TabsContent value="overview">Overview panel</TabsContent>
      </Tabs>
    );
    expect(ref.current).toBeInstanceOf(HTMLDivElement);
  });

  it("only shows the panel for the active tab", () => {
    render(<Fixture />);
    expect(screen.getByText("Overview panel")).toBeInTheDocument();
    expect(screen.queryByText("Logs panel")).not.toBeInTheDocument();
  });

  it("switches panels when a tab is clicked", async () => {
    render(<Fixture />);
    await userEvent.click(screen.getByRole("tab", { name: "Logs" }));
    expect(screen.getByText("Logs panel")).toBeInTheDocument();
    expect(screen.queryByText("Overview panel")).not.toBeInTheDocument();
  });

  it("moves selection with ArrowRight/ArrowLeft", async () => {
    render(<Fixture />);
    screen.getByRole("tab", { name: "Overview" }).focus();
    await userEvent.keyboard("{ArrowRight}");
    expect(screen.getByRole("tab", { name: "Logs" })).toHaveFocus();
    expect(screen.getByText("Logs panel")).toBeInTheDocument();
    await userEvent.keyboard("{ArrowLeft}");
    expect(screen.getByRole("tab", { name: "Overview" })).toHaveFocus();
  });

  it("throws when TabsTrigger is used outside Tabs", () => {
    const spy = vi.spyOn(console, "error").mockImplementation(() => {});
    expect(() => render(<TabsTrigger value="a">Oops</TabsTrigger>)).toThrow(
      "TabsTrigger must be used within Tabs"
    );
    spy.mockRestore();
  });
});
