import React from "react";
import { cn } from "../../../lib/utils";
import { useClickOutside } from "../internal/useClickOutside";
import { useEscapeKey } from "../internal/useEscapeKey";

export interface PopoverProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** The element that toggles the popover — wire its own onClick to flip `open`. */
  trigger: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}

export function Popover({ open, onOpenChange, trigger, children, className }: PopoverProps) {
  const containerRef = React.useRef<HTMLDivElement>(null);
  useClickOutside(containerRef, () => onOpenChange(false), open);
  useEscapeKey(() => onOpenChange(false), open);

  return (
    <div ref={containerRef} className="relative inline-block">
      {trigger}
      {open && (
        <div
          className={cn(
            "absolute z-50 mt-2 min-w-[12rem] rounded-[var(--ds-radius-lg)] border border-[var(--ds-border)]",
            "bg-[var(--ds-surface)] p-4 text-sm text-[var(--ds-text)] shadow-lg",
            className
          )}
        >
          {children}
        </div>
      )}
    </div>
  );
}
