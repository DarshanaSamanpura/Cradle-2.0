import React from "react";
import { cn } from "../../../lib/utils";
import { useToastStore } from "./store";
import type { ToastItem, ToastVariant } from "./store";

const variantClasses: Record<ToastVariant, string> = {
  default: "border-[var(--ds-border)] text-[var(--ds-text)]",
  success: "border-[var(--ds-success)] text-[var(--ds-success)]",
  error: "border-[var(--ds-error)] text-[var(--ds-error)]",
};

const AUTO_DISMISS_MS = 5000;

function ToastCard({
  item,
  onDismiss,
}: {
  item: ToastItem;
  onDismiss: (id: string) => void;
}) {
  React.useEffect(() => {
    const timer = window.setTimeout(() => onDismiss(item.id), AUTO_DISMISS_MS);
    return () => window.clearTimeout(timer);
  }, [item.id, onDismiss]);

  return (
    <div
      role="status"
      className={cn(
        "flex items-start gap-3 rounded-[var(--ds-radius-lg)] border bg-[var(--ds-surface)] p-4 shadow-lg",
        variantClasses[item.variant ?? "default"]
      )}
    >
      <div className="flex-1">
        <p className="text-sm font-medium">{item.title}</p>
        {item.description && <p className="text-sm opacity-80">{item.description}</p>}
      </div>
      <button
        aria-label="Dismiss notification"
        onClick={() => onDismiss(item.id)}
        className="text-[var(--ds-text-muted)] hover:text-[var(--ds-text)]"
      >
        &times;
      </button>
    </div>
  );
}

export function Toaster() {
  const toasts = useToastStore((s) => s.toasts);
  const dismiss = useToastStore((s) => s.dismiss);

  if (toasts.length === 0) return null;

  return (
    <div
      aria-live="polite"
      aria-atomic="false"
      className="pointer-events-none fixed bottom-4 right-4 z-50 flex w-80 flex-col gap-2"
    >
      {toasts.map((item) => (
        <div key={item.id} className="pointer-events-auto">
          <ToastCard item={item} onDismiss={dismiss} />
        </div>
      ))}
    </div>
  );
}
