import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In `make dev` (local): defaults to localhost:8000.
// In docker-compose.dev.yml: BACKEND_URL points to the backend container
// so the Vite proxy reaches it over Docker's network. Chat streaming rides
// this same proxy — SSE is plain HTTP, no separate upgrade config needed.
const backendUrl = process.env.BACKEND_URL ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": backendUrl,
    },
  },
});
