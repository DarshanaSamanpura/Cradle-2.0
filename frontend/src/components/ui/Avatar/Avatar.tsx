import React from "react";
import { cn } from "../../../lib/utils";

export type AvatarSize = "sm" | "md" | "lg";

export interface AvatarProps extends React.HTMLAttributes<HTMLSpanElement> {
  src?: string;
  alt?: string;
  /** Initials or short text shown when src is absent or fails to load. */
  fallback: string;
  size?: AvatarSize;
}

const sizeClasses: Record<AvatarSize, string> = {
  sm: "h-8 w-8 text-xs",
  md: "h-10 w-10 text-sm",
  lg: "h-12 w-12 text-base",
};

export const Avatar = React.forwardRef<HTMLSpanElement, AvatarProps>(
  ({ className, src, alt = "", fallback, size = "md", ...props }, ref) => {
    const [imgFailed, setImgFailed] = React.useState(false);
    const showImage = Boolean(src) && !imgFailed;

    return (
      <span
        ref={ref}
        className={cn(
          "inline-flex shrink-0 items-center justify-center overflow-hidden rounded-full",
          "bg-[var(--ds-accent)] font-medium text-white",
          sizeClasses[size],
          className
        )}
        {...props}
      >
        {showImage ? (
          <img
            src={src}
            alt={alt}
            className="h-full w-full object-cover"
            onError={() => setImgFailed(true)}
          />
        ) : (
          <span role={alt ? "img" : undefined} aria-label={alt || undefined}>
            {fallback}
          </span>
        )}
      </span>
    );
  }
);
Avatar.displayName = "Avatar";
