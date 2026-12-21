import React from "react";
import { cn } from "../../../lib/utils";
import { useEscapeKey } from "../internal/useEscapeKey";

type TooltipTriggerProps = React.HTMLAttributes<HTMLElement>;

export interface TooltipProps {
  content: React.ReactNode;
  /** A single focusable/hoverable element — its handlers are composed with the tooltip's own. */
  children: React.ReactElement<TooltipTriggerProps>;
  delayMs?: number;
  className?: string;
}

function composeHandlers<E>(a: ((event: E) => void) | undefined, b: (event: E) => void) {
  return (event: E) => {
    a?.(event);
    b(event);
  };
}

export function Tooltip({ content, children, delayMs = 300, className }: TooltipProps) {
  const [visible, setVisible] = React.useState(false);
  const timeoutRef = React.useRef<number | undefined>(undefined);
  const id = React.useId();

  function show() {
    window.clearTimeout(timeoutRef.current);
    timeoutRef.current = window.setTimeout(() => setVisible(true), delayMs);
  }

  function hide() {
    window.clearTimeout(timeoutRef.current);
    setVisible(false);
  }

  React.useEffect(() => () => window.clearTimeout(timeoutRef.current), []);
  useEscapeKey(hide, visible);

  const trigger = React.cloneElement(children, {
    onMouseEnter: composeHandlers(children.props.onMouseEnter, show),
    onMouseLeave: composeHandlers(children.props.onMouseLeave, hide),
    onFocus: composeHandlers(children.props.onFocus, show),
    onBlur: composeHandlers(children.props.onBlur, hide),
    "aria-describedby": visible ? id : children.props["aria-describedby"],
  });

  return (
    <span className="relative inline-block">
      {trigger}
      {visible && (
        <span
          id={id}
          role="tooltip"
          className={cn(
            "absolute z-50 mt-2 whitespace-nowrap rounded-[var(--ds-radius)] bg-[var(--ds-text)] px-2 py-1 text-xs text-white",
            className
          )}
        >
          {content}
        </span>
      )}
    </span>
  );
}
