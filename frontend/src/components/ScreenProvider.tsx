import { type ReactElement, type ReactNode, useState } from "react";
import { ScreenContext, createScreenRegistry } from "../lib/screen";

/**
 * Holds the current screen's description and the form open on it, for the
 * Assistant panel (`lib/screen.ts`). Put it once around the signed-in routes, with
 * `<AssistantPanel>` inside it.
 */
export function ScreenProvider({ children }: { children: ReactNode }): ReactElement {
  const [registry] = useState(createScreenRegistry);
  return <ScreenContext.Provider value={registry}>{children}</ScreenContext.Provider>;
}
