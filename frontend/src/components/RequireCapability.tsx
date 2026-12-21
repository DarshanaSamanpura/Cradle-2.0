import type { ReactElement } from "react";
import { Navigate } from "react-router-dom";
import { Spinner } from "./ui/Spinner";
import { useEntitlements } from "../lib/entitlements";
import { useAuth } from "../store/auth";

/**
 * Renders `children` only for a user holding `capability`; anyone else is
 * redirected — never shown a 403 page, which would advertise the route.
 * Fails closed: while entitlements cannot be read, nothing is rendered.
 *
 * A courtesy like `useCan`, not a control — the endpoints behind the page
 * check again. Per-user mode only.
 */
export function RequireCapability({
  capability,
  children,
  redirectTo = "/",
}: RequireCapabilityProps): ReactElement {
  const token = useAuth((s) => s.token);
  const { data, isPending, isError } = useEntitlements();

  if (!token) return <Navigate to="/login" replace />;
  if (isPending) {
    return (
      <div className="h-full flex items-center justify-center">
        <Spinner label="Checking access" />
      </div>
    );
  }
  if (isError || !data.capabilities.includes(capability)) {
    return <Navigate to={redirectTo} replace />;
  }
  return children;
}

interface RequireCapabilityProps {
  capability: string;
  children: ReactElement;
  /** Where an unentitled user goes. Defaults to the home page. */
  redirectTo?: string;
}
