import type { ReactElement } from "react";
import { Button } from "./ui/Button";
import { Refusal } from "./Refusal";
import { useChooseSeat } from "../lib/seats";
import { cn } from "../lib/utils";
import type { SeatRef } from "../types/org";

/**
 * The seats a person holds, to act in one. Deliberately plain: a project
 * restyles it, or builds its own switcher on `useSeats`/`useChooseSeat`.
 * A refusal is shown in the server's words, through `Refusal`.
 */
export function SeatChooser({ seats, chosen = null, className }: SeatChooserProps): ReactElement {
  const choose = useChooseSeat();
  return (
    <section aria-labelledby="seat-chooser-title" className={cn("space-y-3", className)}>
      <h2 id="seat-chooser-title" className="text-base font-semibold">
        Choose the seat to act in
      </h2>
      <p className="text-sm text-gray-500">
        You hold more than one position. What you see and may do depends on the one you act in.
      </p>
      <ul className="space-y-2">
        {seats.map((seat) => (
          <li key={seat.id}>
            <Button
              variant={seat.id === chosen ? "primary" : "outline"}
              aria-pressed={seat.id === chosen}
              disabled={choose.isPending}
              onClick={() => choose.mutate(seat.id)}
              className="w-full justify-start"
            >
              {seat.title}
            </Button>
          </li>
        ))}
      </ul>
      <Refusal error={choose.error} />
    </section>
  );
}

interface SeatChooserProps {
  seats: SeatRef[];
  /** The seat acted in now, marked as pressed. */
  chosen?: string | null;
  className?: string;
}
