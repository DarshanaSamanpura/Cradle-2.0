import { beforeEach, describe, expect, it, vi, type Mock } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import type { ReactElement } from "react";
import { axe } from "jest-axe";
import { api, ApiError } from "../src/lib/api";
import { isSeatRequired } from "../src/lib/seats";
import { SeatGate } from "../src/components/SeatGate";
import { SeatChooser } from "../src/components/SeatChooser";
import { useAuth } from "../src/store/auth";
import type { MySeats } from "../src/types/org";

vi.mock("../src/lib/api", async (importActual) => {
  const actual = await importActual<typeof import("../src/lib/api")>();
  return { ...actual, api: { ...actual.api, mySeats: vi.fn(), chooseSeat: vi.fn() } };
});

const mySeats = api.mySeats as unknown as Mock;
const chooseSeat = api.chooseSeat as unknown as Mock;

const AP = { id: "s-ap", title: "AP Accountant" };
const PAYROLL = { id: "s-pay", title: "Payroll" };

function held(chosen: string | null, ...seats: { id: string; title: string }[]): MySeats {
  return { seats, chosen };
}

function renderWith(ui: ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

const page = <p>the page</p>;

beforeEach(() => {
  mySeats.mockReset();
  chooseSeat.mockReset();
  useAuth.setState({ token: "tok", userId: "u1", email: "a@b.com" });
});

describe("isSeatRequired", () => {
  it("is true only for the coded 409", () => {
    expect(isSeatRequired(new ApiError(409, "choose", undefined, "seat_required"))).toBe(true);
    expect(isSeatRequired(new ApiError(409, "a group with that name exists"))).toBe(false);
    expect(isSeatRequired(new ApiError(403, "x", undefined, "seat_required"))).toBe(false);
    expect(isSeatRequired(new Error("409"))).toBe(false);
  });
});

describe("SeatGate", () => {
  it("passes straight through with no seat or one", async () => {
    mySeats.mockResolvedValue(held(null, AP));
    renderWith(<SeatGate>{page}</SeatGate>);
    expect(await screen.findByText("the page")).toBeInTheDocument();
    expect(mySeats).toHaveBeenCalledWith("tok");
  });

  it("passes through once a seat is chosen", async () => {
    mySeats.mockResolvedValue(held(PAYROLL.id, AP, PAYROLL));
    renderWith(<SeatGate>{page}</SeatGate>);
    expect(await screen.findByText("the page")).toBeInTheDocument();
  });

  it("offers the choice in place of the page, then shows the page as that seat", async () => {
    mySeats.mockResolvedValueOnce(held(null, AP, PAYROLL));
    chooseSeat.mockResolvedValue({ seat_id: PAYROLL.id, token: "tok-payroll" });
    renderWith(<SeatGate>{page}</SeatGate>);

    await userEvent.click(await screen.findByRole("button", { name: "Payroll" }));
    expect(chooseSeat).toHaveBeenCalledWith("tok", PAYROLL.id);
    mySeats.mockResolvedValue(held(PAYROLL.id, AP, PAYROLL));
    expect(await screen.findByText("the page")).toBeInTheDocument();
    expect(useAuth.getState().token).toBe("tok-payroll");
    expect(useAuth.getState().email).toBe("a@b.com"); // same person, new token
  });

  it("renders the page when the seats cannot be read — the server decides", async () => {
    mySeats.mockRejectedValue(new ApiError(500, "boom"));
    renderWith(<SeatGate>{page}</SeatGate>);
    expect(await screen.findByText("the page")).toBeInTheDocument();
  });

  it("offers the choice when a request comes back seat_required mid-session", async () => {
    mySeats.mockResolvedValueOnce(held(null, AP));
    function Page() {
      const q = useQuery({
        queryKey: ["page"],
        queryFn: () => Promise.reject(new ApiError(409, "choose", undefined, "seat_required")),
      });
      return <p>{q.isError ? "page failed" : "the page"}</p>;
    }
    renderWith(<SeatGate><Page /></SeatGate>);
    mySeats.mockResolvedValue(held(null, AP, PAYROLL)); // appointed to a second seat
    expect(await screen.findByRole("heading", { name: /choose the seat/i })).toBeInTheDocument();
  });
});

describe("SeatChooser", () => {
  it("shows a refusal in the server's words", async () => {
    chooseSeat.mockRejectedValue(new ApiError(403, "you do not hold that seat"));
    renderWith(<SeatChooser seats={[AP, PAYROLL]} />);
    await userEvent.click(screen.getByRole("button", { name: "AP Accountant" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("you do not hold that seat");
  });

  it("marks the seat acted in and has no a11y violations", async () => {
    const { container } = renderWith(<SeatChooser seats={[AP, PAYROLL]} chosen={AP.id} />);
    expect(screen.getByRole("button", { name: "AP Accountant" })).toHaveAttribute(
      "aria-pressed", "true");
    expect(await axe(container)).toHaveNoViolations();
  });
});

describe("SeatGate signed out", () => {
  it("leaves it to the auth guard", async () => {
    useAuth.setState({ token: null, userId: null, email: null });
    renderWith(<SeatGate>{page}</SeatGate>);
    expect(screen.getByText("the page")).toBeInTheDocument();
    await waitFor(() => expect(mySeats).not.toHaveBeenCalled());
  });
});
