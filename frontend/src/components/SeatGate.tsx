import type { ReactElement } from "react";
import { SeatChooser } from "./SeatChooser";
import { Spinner } from "./ui/Spinner";
import { needsChoice, useRefetchSeatsOnSeatRequired, useSeats } from "../lib/seats";
import { useAuth } from "../store/auth";

/**
 * Renders `children` once the person has a seat to act in: holding none or one
 * passes straight through; holding several with none chosen shows the chooser
 * in place of the page — never a redirect, so the URL they asked for survives
 * the choice. Wrap signed-in routes in it, inside the auth guard. Per-user
 * mode only.
 *
 * If the seats cannot be read, the page renders and its own requests report
 * what is wrong: the gate is a convenience, the server decides.
 */
export function SeatGate({ children }: SeatGateProps): ReactElement {
  useRefetchSeatsOnSeatRequired();
  const token = useAuth((s) => s.token);
  const { data, isPending, isError } = useSeats();

  if (!token) return children; // signed out: the auth guard decides
  if (isPending) {
    return (
      <div className="h-full flex items-center justify-center">
        <Spinner label="Loading your seats" />
      </div>
    );
  }
  if (!isError && needsChoice(data)) {
    return (
      <div className="h-full flex items-center justify-center p-4">
        <SeatChooser seats={data.seats} className="w-full max-w-sm" />
      </div>
    );
  }
  return children;
}

interface SeatGateProps {
  children: ReactElement;
}
