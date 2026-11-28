import preact from "@preact/preset-vite";
import { defineConfig } from "vite";

// Dev only: the browser talks to the gateway through /api; nothing else is reachable.
export default defineConfig({
  plugins: [preact()],
  server: { proxy: { "/api": process.env.GATEWAY_URL ?? "http://localhost:8080" } },
  test: { environment: "happy-dom", include: ["tests/**/*.test.tsx", "tests/**/*.test.ts"] },
});
