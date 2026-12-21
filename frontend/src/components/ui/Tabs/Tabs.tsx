import React from "react";
import { cn } from "../../../lib/utils";

interface TabsContextValue {
  value: string;
  setValue: (value: string) => void;
  idPrefix: string;
}

const TabsContext = React.createContext<TabsContextValue | null>(null);

function useTabsContext(component: string) {
  const ctx = React.useContext(TabsContext);
  if (!ctx) {
    throw new Error(`${component} must be used within Tabs`);
  }
  return ctx;
}

export interface TabsProps extends Omit<React.HTMLAttributes<HTMLDivElement>, "onChange"> {
  value: string;
  onValueChange: (value: string) => void;
}

export const Tabs = React.forwardRef<HTMLDivElement, TabsProps>(
  ({ className, value, onValueChange, children, ...props }, ref) => {
    const idPrefix = React.useId();
    return (
      <TabsContext.Provider value={{ value, setValue: onValueChange, idPrefix }}>
        <div ref={ref} className={cn("flex flex-col gap-2", className)} {...props}>
          {children}
        </div>
      </TabsContext.Provider>
    );
  }
);
Tabs.displayName = "Tabs";

export type TabsListProps = React.HTMLAttributes<HTMLDivElement>;

export const TabsList = React.forwardRef<HTMLDivElement, TabsListProps>(
  ({ className, onKeyDown, ...props }, ref) => {
    const localRef = React.useRef<HTMLDivElement>(null);
    React.useImperativeHandle(ref, () => localRef.current as HTMLDivElement);

    function handleKeyDown(event: React.KeyboardEvent<HTMLDivElement>) {
      onKeyDown?.(event);
      const tabs = Array.from(localRef.current?.querySelectorAll<HTMLElement>('[role="tab"]') ?? []);
      if (tabs.length === 0) return;
      const currentIndex = tabs.indexOf(document.activeElement as HTMLElement);

      if (event.key === "ArrowRight") {
        event.preventDefault();
        const next = tabs[(currentIndex + 1 + tabs.length) % tabs.length];
        next.focus();
        next.click();
      } else if (event.key === "ArrowLeft") {
        event.preventDefault();
        const prev = tabs[(currentIndex - 1 + tabs.length) % tabs.length];
        prev.focus();
        prev.click();
      }
    }

    return (
      <div
        ref={localRef}
        role="tablist"
        onKeyDown={handleKeyDown}
        className={cn("inline-flex gap-1 border-b border-[var(--ds-border)]", className)}
        {...props}
      />
    );
  }
);
TabsList.displayName = "TabsList";

export interface TabsTriggerProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  value: string;
}

export const TabsTrigger = React.forwardRef<HTMLButtonElement, TabsTriggerProps>(
  ({ className, value, ...props }, ref) => {
    const ctx = useTabsContext("TabsTrigger");
    const selected = ctx.value === value;
    return (
      <button
        ref={ref}
        type="button"
        role="tab"
        id={`${ctx.idPrefix}-tab-${value}`}
        aria-selected={selected}
        aria-controls={`${ctx.idPrefix}-panel-${value}`}
        tabIndex={selected ? 0 : -1}
        onClick={() => ctx.setValue(value)}
        className={cn(
          "border-b-2 px-3 py-2 text-sm font-medium transition-colors duration-[var(--ds-duration)]",
          selected
            ? "border-[var(--ds-accent)] text-[var(--ds-text)]"
            : "border-transparent text-[var(--ds-text-muted)] hover:text-[var(--ds-text)]",
          className
        )}
        {...props}
      />
    );
  }
);
TabsTrigger.displayName = "TabsTrigger";

export interface TabsContentProps extends React.HTMLAttributes<HTMLDivElement> {
  value: string;
}

export const TabsContent = React.forwardRef<HTMLDivElement, TabsContentProps>(
  ({ className, value, ...props }, ref) => {
    const ctx = useTabsContext("TabsContent");
    if (ctx.value !== value) return null;
    return (
      <div
        ref={ref}
        role="tabpanel"
        id={`${ctx.idPrefix}-panel-${value}`}
        aria-labelledby={`${ctx.idPrefix}-tab-${value}`}
        className={cn("pt-2 text-sm text-[var(--ds-text)]", className)}
        {...props}
      />
    );
  }
);
TabsContent.displayName = "TabsContent";
