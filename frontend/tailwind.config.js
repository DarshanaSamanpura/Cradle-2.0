/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Default Cradle palette — overridden per-agent in AGENT.md §1 voice
        ink: "#1a1a1a",
        cradle: {
          50: "#f5f3ff",
          500: "#7c5cff",
          700: "#5b3fd1",
        },
      },
    },
  },
  plugins: [],
};
