import React from "react";
import { cn } from "../../../lib/utils";

interface AccordionContextValue {
  openItems: Set<string>;
  toggle: (value: string) => void;
}

const AccordionContext = React.createContext<AccordionContextValue | null>(null);

export interface AccordionProps extends Omit<React.HTMLAttributes<HTMLDivElement>, "onChange"> {
  type?: "single" | "multiple";
  defaultValue?: string | string[];
}

export const Accordion = React.forwardRef<HTMLDivElement, AccordionProps>(
  ({ className, type = "single", defaultValue, children, ...props }, ref) => {
    const [openItems, setOpenItems] = React.useState<Set<string>>(() => {
      if (!defaultValue) return new Set();
      return new Set(Array.isArray(defaultValue) ? defaultValue : [defaultValue]);
    });

    function toggle(value: string) {
      setOpenItems((prev) => {
        const isOpen = prev.has(value);
        const next = type === "single" ? new Set<string>() : new Set(prev);
        if (isOpen) {
          next.delete(value);
        } else {
          next.add(value);
        }
        return next;
      });
    }

    return (
      <AccordionContext.Provider value={{ openItems, toggle }}>
        <div ref={ref} className={cn("flex flex-col", className)} {...props}>
          {children}
        </div>
      </AccordionContext.Provider>
    );
  }
);
Accordion.displayName = "Accordion";

interface AccordionItemContextValue {
  value: string;
}

const AccordionItemContext = React.createContext<AccordionItemContextValue | null>(null);

export interface AccordionItemProps extends React.HTMLAttributes<HTMLDivElement> {
  value: string;
}

export const AccordionItem = React.forwardRef<HTMLDivElement, AccordionItemProps>(
  ({ className, value, children, ...props }, ref) => {
    return (
      <AccordionItemContext.Provider value={{ value }}>
        <div ref={ref} className={cn("border-b border-[var(--ds-border)]", className)} {...props}>
          {children}
        </div>
      </AccordionItemContext.Provider>
    );
  }
);
AccordionItem.displayName = "AccordionItem";

function useAccordionItem(component: string) {
  const accordionCtx = React.useContext(AccordionContext);
  const itemCtx = React.useContext(AccordionItemContext);
  if (!accordionCtx || !itemCtx) {
    throw new Error(`${component} must be used within an AccordionItem inside an Accordion`);
  }
  return { ...accordionCtx, ...itemCtx, open: accordionCtx.openItems.has(itemCtx.value) };
}

export type AccordionTriggerProps = React.ButtonHTMLAttributes<HTMLButtonElement>;

export const AccordionTrigger = React.forwardRef<HTMLButtonElement, AccordionTriggerProps>(
  ({ className, children, ...props }, ref) => {
    const { open, value, toggle } = useAccordionItem("AccordionTrigger");
    return (
      <button
        ref={ref}
        type="button"
        aria-expanded={open}
        onClick={() => toggle(value)}
        className={cn(
          "flex w-full items-center justify-between py-3 text-left text-sm font-medium text-[var(--ds-text)]",
          "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ds-accent)]",
          className
        )}
        {...props}
      >
        {children}
        <span
          aria-hidden="true"
          className={cn(
            "ml-2 transition-transform duration-[var(--ds-duration)]",
            open && "rotate-180"
          )}
        >
          &#9662;
        </span>
      </button>
    );
  }
);
AccordionTrigger.displayName = "AccordionTrigger";

export type AccordionContentProps = React.HTMLAttributes<HTMLDivElement>;

export const AccordionContent = React.forwardRef<HTMLDivElement, AccordionContentProps>(
  ({ className, children, ...props }, ref) => {
    const { open } = useAccordionItem("AccordionContent");
    if (!open) return null;
    return (
      <div ref={ref} className={cn("pb-3 text-sm text-[var(--ds-text-muted)]", className)} {...props}>
        {children}
      </div>
    );
  }
);
AccordionContent.displayName = "AccordionContent";
