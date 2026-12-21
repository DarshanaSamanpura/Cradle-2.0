import React from "react";
import { cn } from "../../../lib/utils";

export interface ProgressProps extends React.HTMLAttributes<HTMLDivElement> {
  value: number;
  max?: number;
}

export const Progress = React.forwardRef<HTMLDivElement, ProgressProps>(
  ({ className, value, max = 100, ...props }, ref) => {
    const clamped = Math.min(Math.max(value, 0), max);
    const percent = (clamped / max) * 100;

    return (
      <div
        ref={ref}
        role="progressbar"
        aria-valuenow={clamped}
        aria-valuemin={0}
        aria-valuemax={max}
        className={cn(
          "h-2 w-full overflow-hidden rounded-[var(--ds-radius-xl)] bg-[var(--ds-border)]",
          className
        )}
        {...props}
      >
        <div
          className="h-full bg-[var(--ds-accent)] transition-[width] duration-[var(--ds-duration)] ease-[var(--ds-easing)]"
          style={{ width: `${percent}%` }}
        />
      </div>
    );
  }
);
Progress.displayName = "Progress";
