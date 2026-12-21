import React from "react";
import { cn } from "../../../lib/utils";

export type SwitchProps = Omit<React.InputHTMLAttributes<HTMLInputElement>, "type">;

export const Switch = React.forwardRef<HTMLInputElement, SwitchProps>(
  ({ className, ...props }, ref) => {
    return (
      <label className={cn("relative inline-flex h-6 w-11 shrink-0 items-center", className)}>
        <input ref={ref} type="checkbox" role="switch" className="peer sr-only" {...props} />
        <span
          aria-hidden="true"
          className={cn(
            "absolute inset-0 rounded-full bg-[var(--ds-border)]",
            "transition-colors duration-[var(--ds-duration)] ease-[var(--ds-easing)]",
            "peer-checked:bg-[var(--ds-accent)]",
            "peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-[var(--ds-accent)]",
            "peer-disabled:opacity-50"
          )}
        />
        <span
          aria-hidden="true"
          className={cn(
            "pointer-events-none absolute left-1 h-4 w-4 rounded-full bg-white",
            "transition-transform duration-[var(--ds-duration)] ease-[var(--ds-easing)]",
            "peer-checked:translate-x-5"
          )}
        />
      </label>
    );
  }
);
Switch.displayName = "Switch";
