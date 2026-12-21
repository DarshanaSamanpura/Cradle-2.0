import React from "react";
import { cn } from "../../../lib/utils";

export interface DialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  children: React.ReactNode;
  className?: string;
}

/**
 * Wraps the native <dialog> element via showModal()/close() instead of a
 * hand-built focus trap — the browser owns focus-trapping, Escape-to-close,
 * and top-layer stacking for free. Consumers control open/close themselves;
 * there's no DialogClose sub-component, since the parent already owns
 * onOpenChange and can pass it to its own close button.
 */
export function Dialog({ open, onOpenChange, children, className }: DialogProps) {
  const ref = React.useRef<HTMLDialogElement>(null);

  React.useEffect(() => {
    const node = ref.current;
    if (!node) return;
    if (open && !node.open) {
      node.showModal();
    } else if (!open && node.open) {
      node.close();
    }
  }, [open]);

  React.useEffect(() => {
    const node = ref.current;
    if (!node) return;

    function handleClose() {
      onOpenChange(false);
    }

    node.addEventListener("close", handleClose);
    return () => node.removeEventListener("close", handleClose);
  }, [onOpenChange]);

  return (
    <dialog
      ref={ref}
      onClick={(event) => {
        if (event.target === ref.current) onOpenChange(false);
      }}
      className={cn(
        "m-auto rounded-[var(--ds-radius-lg)] border border-[var(--ds-border)] bg-[var(--ds-surface)] p-0 text-[var(--ds-text)] backdrop:bg-black/50",
        className
      )}
    >
      <div className="p-6">{children}</div>
    </dialog>
  );
}

export type DialogSectionProps = React.HTMLAttributes<HTMLDivElement>;

export function DialogHeader({ className, ...props }: DialogSectionProps) {
  return <div className={cn("flex flex-col space-y-1.5", className)} {...props} />;
}

export type DialogTitleProps = React.HTMLAttributes<HTMLHeadingElement>;

export function DialogTitle({ className, ...props }: DialogTitleProps) {
  return <h2 className={cn("text-lg font-semibold text-[var(--ds-text)]", className)} {...props} />;
}

export type DialogDescriptionProps = React.HTMLAttributes<HTMLParagraphElement>;

export function DialogDescription({ className, ...props }: DialogDescriptionProps) {
  return <p className={cn("text-sm text-[var(--ds-text-muted)]", className)} {...props} />;
}

export function DialogFooter({ className, ...props }: DialogSectionProps) {
  return <div className={cn("flex justify-end gap-2 pt-4", className)} {...props} />;
}
