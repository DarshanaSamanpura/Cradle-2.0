import React from "react";
import { cn } from "../../../lib/utils";

export interface SelectProps extends React.SelectHTMLAttributes<HTMLSelectElement> {
  invalid?: boolean;
}

/**
 * Styled wrapper around the native <select>. Deliberately not a custom
 * listbox: native <select> gives correct keyboard/a11y behavior for free.
 */
export const Select = React.forwardRef<HTMLSelectElement, SelectProps>(
  ({ className, invalid = false, children, ...props }, ref) => {
    return (
      <div className="relative">
        <select
          ref={ref}
          aria-invalid={invalid || undefined}
          className={cn(
            "w-full appearance-none rounded-[var(--ds-radius)] border bg-[var(--ds-surface)] py-2 pl-3 pr-8 text-sm text-[var(--ds-text)]",
            "transition-colors duration-[var(--ds-duration)] ease-[var(--ds-easing)]",
            "focus-visible:outline-none focus-visible:border-[var(--ds-accent)]",
            "disabled:opacity-50 disabled:cursor-not-allowed",
            invalid ? "border-[var(--ds-error)]" : "border-[var(--ds-border)]",
            className
          )}
          {...props}
        >
          {children}
        </select>
        <svg
          aria-hidden="true"
          viewBox="0 0 20 20"
          className="pointer-events-none absolute right-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--ds-text-muted)]"
        >
          <path
            d="M5.5 7.5L10 12l4.5-4.5"
            stroke="currentColor"
            strokeWidth="1.5"
            fill="none"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </div>
    );
  }
);
Select.displayName = "Select";
