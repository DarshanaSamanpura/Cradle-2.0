// Zustand store for the JWT token + user identity. Persisted to
// localStorage so a refresh keeps the user logged in.

import { create } from "zustand";
import { persist } from "zustand/middleware";

interface AuthState {
  token: string | null;
  userId: string | null;
  email: string | null;
  setAuth: (auth: { token: string; userId: string; email: string }) => void;
  /** Replace the token only — a seat choice re-issues it for the same user. */
  setToken: (token: string) => void;
  clear: () => void;
}

export const useAuth = create<AuthState>()(
  persist(
    (set) => ({
      token: null,
      userId: null,
      email: null,
      setAuth: ({ token, userId, email }) =>
        set({ token, userId, email }),
      setToken: (token) => set({ token }),
      clear: () => set({ token: null, userId: null, email: null }),
    }),
    { name: "cradle-auth" }
  )
);
