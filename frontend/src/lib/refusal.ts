// What a failed request says to the person — the words `<Refusal>` renders.
//
// DERIVED FROM docs/guides/FRONTEND-CONFORMANCE.md (refusals verbatim; 404 says
// only "not found"). Use `<Refusal>` in screens; this is for a toast or any
// place a component does not fit.

import { isApiError } from "./api";

export function refusalText(error: unknown): string {
  if (!isApiError(error)) return "Could not reach the server. Check your connection and try again.";
  if (error.status === 404) return "Not found.";
  if (error.detail === "not permitted" && error.capability) {
    return `Not permitted: this needs ${error.capability}.`;
  }
  return error.detail;
}
