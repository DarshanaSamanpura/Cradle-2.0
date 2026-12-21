// jest-axe ships Jest typings only; this adds its matcher to vitest's
// expect, which tests/setup.ts extends with it at runtime.
import "vitest";

declare module "vitest" {
  interface Assertion<T = unknown> {
    toHaveNoViolations(): T;
  }
}
