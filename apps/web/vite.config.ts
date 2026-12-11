import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    // "@/..." resolves to src/, from the paths entry in tsconfig.json.
    tsconfigPaths: true,
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}", "scripts/**/*.test.ts"],
    // Playwright specs live in e2e/ and run only through `make test-e2e`.
    exclude: ["e2e/**", "node_modules/**"],
    // The ESLint rule tests lint snippets with a typed program (typescript-eslint). One lint takes
    // 1 to 5 seconds on a busy host, so the 5 second default made them fail under load.
    testTimeout: 30_000,
    // The same load starves a worker that runs a cheap hook (an afterEach or afterAll), and the
    // 10 second default for hooks made those fail.
    hookTimeout: 30_000,
  },
});
