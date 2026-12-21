import React from "react";
import { cn } from "../../../lib/utils";

export interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  invalid?: boolean;
}

export const Input = React.forwardRef<HTMLInputElement, InputProps>(
  ({ className, invalid = false, ...props }, ref) => {
    return (
      <input
        ref={ref}
        aria-invalid={invalid || undefined}
        className={cn(
          "w-full rounded-[var(--ds-radius)] border bg-[var(--ds-surface)] px-3 py-2 text-sm text-[var(--ds-text)]",
          "placeholder:text-[var(--ds-text-muted)]",
          "transition-colors duration-[var(--ds-duration)] ease-[var(--ds-easing)]",
          "focus-visible:outline-none focus-visible:border-[var(--ds-accent)]",
          "disabled:opacity-50 disabled:cursor-not-allowed",
          invalid ? "border-[var(--ds-error)]" : "border-[var(--ds-border)]",
          className
        )}
        {...props}
      />
    );
  }
);
Input.displayName = "Input";
