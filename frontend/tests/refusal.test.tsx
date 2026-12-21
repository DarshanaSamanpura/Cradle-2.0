import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axe } from "jest-axe";
import { ApiError } from "../src/lib/api";
import { refusalText } from "../src/lib/refusal";
import { Refusal } from "../src/components/Refusal";

const reach = "cannot grant payroll:run: the group would be beyond your reach — it grants capabilities you do not hold: payroll:run";

describe("refusalText", () => {
  it("keeps the server's words for 403, 409 and 422", () => {
    expect(refusalText(new ApiError(403, reach))).toBe(reach);
    expect(refusalText(new ApiError(409, "a group named Payroll already exists"))).toBe(
      "a group named Payroll already exists");
    expect(refusalText(new ApiError(422, "name: String should have at least 1 character"))).toBe(
      "name: String should have at least 1 character");
  });

  it("names the missing capability on a plain not permitted", () => {
    expect(refusalText(new ApiError(403, "not permitted", "authz_group:create"))).toBe(
      "Not permitted: this needs authz_group:create.");
  });

  it("says only not found for a 404, whatever the server added", () => {
    expect(refusalText(new ApiError(404, "group 'x' not found in tenant acme"))).toBe("Not found.");
  });

  it("has one sentence for a request that never reached the server", () => {
    expect(refusalText(new TypeError("Failed to fetch"))).toMatch(/could not reach the server/i);
  });
});

describe("Refusal", () => {
  it("renders nothing without an error, or for the seat choice the gate owns", () => {
    const { container, rerender } = render(<Refusal error={null} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<Refusal error={new ApiError(409, "choose", undefined, "seat_required")} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows the refusal as an alert, verbatim", () => {
    render(<Refusal error={new ApiError(403, reach)} />);
    expect(screen.getByRole("alert")).toHaveTextContent(reach);
  });

  it("can be dismissed when the screen allows it", async () => {
    const dismiss = vi.fn();
    render(<Refusal error={new ApiError(409, "taken")} onDismiss={dismiss} />);
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(dismiss).toHaveBeenCalledOnce();
  });

  it("has no a11y violations", async () => {
    const { container } = render(<Refusal error={new ApiError(403, reach)} onDismiss={() => {}} />);
    expect(await axe(container)).toHaveNoViolations();
  });
});
