import React from "react";
import { cn } from "../../../lib/utils";

export type SkeletonProps = React.HTMLAttributes<HTMLDivElement>;

export const Skeleton = React.forwardRef<HTMLDivElement, SkeletonProps>(
  ({ className, ...props }, ref) => {
    return (
      <div
        ref={ref}
        aria-hidden="true"
        className={cn(
          "animate-pulse rounded-[var(--ds-radius)] bg-[var(--ds-border)]",
          className
        )}
        {...props}
      />
    );
  }
);
Skeleton.displayName = "Skeleton";
