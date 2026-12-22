import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// The app reads the real project files (scenarios, outputs, evidence) directly,
// so Vite must be allowed to serve files from the repository root.
const repoRoot = fileURLToPath(new URL("../../../", import.meta.url));

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, fs: { allow: [repoRoot] } },
  preview: { port: 4173 },
  test: { environment: "node", include: ["src/**/*.test.ts"] },
});

