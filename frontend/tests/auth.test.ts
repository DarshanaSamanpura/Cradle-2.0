import { beforeEach, describe, expect, it } from "vitest";
import { useAuth } from "../src/store/auth";

beforeEach(() => {
  useAuth.getState().clear();
  localStorage.clear();
});

describe("useAuth", () => {
  it("starts empty", () => {
    const s = useAuth.getState();
    expect(s.token).toBeNull();
    expect(s.userId).toBeNull();
  });

  it("setAuth writes all fields", () => {
    useAuth.getState().setAuth({ token: "t", userId: "u", email: "e@x" });
    const s = useAuth.getState();
    expect(s.token).toBe("t");
    expect(s.userId).toBe("u");
    expect(s.email).toBe("e@x");
  });

  it("clear empties the store", () => {
    useAuth.getState().setAuth({ token: "t", userId: "u", email: "e@x" });
    useAuth.getState().clear();
    expect(useAuth.getState().token).toBeNull();
  });
});
