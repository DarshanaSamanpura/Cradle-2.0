import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axe } from "jest-axe";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Toaster } from "./Toast";
import { toast, useToastStore } from "./store";

beforeEach(() => {
  useToastStore.setState({ toasts: [] });
});

afterEach(() => {
  vi.useRealTimers();
});

describe("Toaster", () => {
  it("renders nothing when there are no toasts", () => {
    const { container } = render(<Toaster />);
    expect(container).toBeEmptyDOMElement();
  });

  it("has no accessibility violations while a toast is visible", async () => {
    const { container } = render(<Toaster />);
    act(() => {
      toast({ title: "Saved" });
    });
    expect(await axe(container)).toHaveNoViolations();
  });

  it("shows a toast when toast() is called", () => {
    render(<Toaster />);
    act(() => {
      toast({ title: "Agent restarted", description: "Fabric reloaded." });
    });
    expect(screen.getByText("Agent restarted")).toBeInTheDocument();
    expect(screen.getByText("Fabric reloaded.")).toBeInTheDocument();
  });

  it("dismisses a toast when its close button is clicked", async () => {
    render(<Toaster />);
    act(() => {
      toast({ title: "Saved" });
    });
    await userEvent.click(screen.getByRole("button", { name: "Dismiss notification" }));
    await waitFor(() => expect(screen.queryByText("Saved")).not.toBeInTheDocument());
  });

  it("auto-dismisses a toast after 5 seconds", () => {
    vi.useFakeTimers();
    render(<Toaster />);
    act(() => {
      toast({ title: "Saved" });
    });
    expect(screen.getByText("Saved")).toBeInTheDocument();
    act(() => {
      vi.advanceTimersByTime(5000);
    });
    expect(screen.queryByText("Saved")).not.toBeInTheDocument();
  });
});
