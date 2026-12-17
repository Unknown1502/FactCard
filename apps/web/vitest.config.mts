import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";
import path from "node:path";

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { "@": path.resolve(__dirname, ".") } },
  test: { include: ["tests/**/*.test.{ts,tsx}"], environment: "jsdom", globals: true, setupFiles: ["./tests/setup.ts"], css: false, testTimeout: 30000 },
});
