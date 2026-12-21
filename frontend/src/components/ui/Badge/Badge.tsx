import React from "react";
import { cn } from "../../../lib/utils";

export type BadgeVariant = "default" | "outline" | "success" | "error";

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  variant?: BadgeVariant;
}

const variantClasses: Record<BadgeVariant, string> = {
  default: "bg-[var(--ds-accent)] text-white",
  outline: "border border-[var(--ds-border)] text-[var(--ds-text)]",
  success: "bg-[var(--ds-success)] text-white",
  error: "bg-[var(--ds-error)] text-white",
};

export const Badge = React.forwardRef<HTMLSpanElement, BadgeProps>(
  ({ className, variant = "default", ...props }, ref) => {
    return (
      <span
        ref={ref}
        className={cn(
          "inline-flex items-center rounded-[var(--ds-radius-xl)] px-2.5 py-0.5 text-xs font-medium",
          variantClasses[variant],
          className
        )}
        {...props}
      />
    );
  }
);
Badge.displayName = "Badge";
