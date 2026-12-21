import React from "react";
import { cn } from "../../../lib/utils";
import { useClickOutside } from "../internal/useClickOutside";
import { useEscapeKey } from "../internal/useEscapeKey";

export interface DropdownMenuProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** The element that toggles the menu — wire its own onClick to flip `open`. */
  trigger: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}

function focusableItems(menu: HTMLDivElement | null): HTMLElement[] {
  if (!menu) return [];
  return Array.from(menu.querySelectorAll<HTMLElement>('[role="menuitem"]:not(:disabled)'));
}

export function DropdownMenu({ open, onOpenChange, trigger, children, className }: DropdownMenuProps) {
  const containerRef = React.useRef<HTMLDivElement>(null);
  const menuRef = React.useRef<HTMLDivElement>(null);
  useClickOutside(containerRef, () => onOpenChange(false), open);
  useEscapeKey(() => onOpenChange(false), open);

  React.useEffect(() => {
    if (open) {
      focusableItems(menuRef.current)[0]?.focus();
    }
  }, [open]);

  function handleKeyDown(event: React.KeyboardEvent<HTMLDivElement>) {
    const items = focusableItems(menuRef.current);
    if (items.length === 0) return;
    const currentIndex = items.indexOf(document.activeElement as HTMLElement);

    if (event.key === "ArrowDown") {
      event.preventDefault();
      items[(currentIndex + 1 + items.length) % items.length].focus();
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      items[(currentIndex - 1 + items.length) % items.length].focus();
    }
  }

  return (
    <div ref={containerRef} className="relative inline-block">
      {trigger}
      {open && (
        <div
          ref={menuRef}
          role="menu"
          onKeyDown={handleKeyDown}
          className={cn(
            "absolute z-50 mt-2 min-w-[10rem] rounded-[var(--ds-radius-lg)] border border-[var(--ds-border)]",
            "bg-[var(--ds-surface)] p-1 text-[var(--ds-text)] shadow-lg",
            className
          )}
        >
          {children}
        </div>
      )}
    </div>
  );
}

export type DropdownMenuItemProps = React.ButtonHTMLAttributes<HTMLButtonElement>;

export const DropdownMenuItem = React.forwardRef<HTMLButtonElement, DropdownMenuItemProps>(
  ({ className, ...props }, ref) => {
    return (
      <button
        ref={ref}
        role="menuitem"
        type="button"
        className={cn(
          "flex w-full items-center rounded-[var(--ds-radius)] px-2 py-1.5 text-left text-sm",
          "hover:bg-[var(--ds-border)] focus-visible:bg-[var(--ds-border)] focus-visible:outline-none",
          "disabled:opacity-50 disabled:pointer-events-none",
          className
        )}
        {...props}
      />
    );
  }
);
DropdownMenuItem.displayName = "DropdownMenuItem";
