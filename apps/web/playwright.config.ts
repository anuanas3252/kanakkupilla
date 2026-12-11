// End-to-end tests (TEST 4.3). Run them with `make test-e2e`, which builds the images, starts the
// e2e stack, runs every project below, and removes the stack. Chromium only: install it with
// `pnpm --filter web exec playwright install chromium`.
//
// Projects:
//   stack-setup     creates the owner on the stack (e2e/global.setup.ts); its teardown,
//   stack-teardown, deletes the owner's credentials after the stack tests.
//   stack           the production images behind Caddy at https://e2e.kanakku.localhost:9443.
//                   Caddy's local CA signs the certificate, and only tests use it, so
//                   ignoreHTTPSErrors is on. Chromium resolves *.localhost to this machine.
//   design          /_design on the Vite dev server (the page is not in production builds). It
//                   needs no stack. The screenshot baselines are for Linux and this Chromium.
import { defineConfig, devices } from "@playwright/test";
import { DESIGN_ORIGIN, STACK_ORIGIN } from "./e2e/stack";

export default defineConfig({
  testDir: "./e2e",
  forbidOnly: Boolean(process.env.CI),
  // A failure is a finding to fix, not to retry.
  retries: 0,
  // The stack tests share one owner, and several of them end the owner's other sessions, so they
  // run one at a time.
  workers: 1,
  fullyParallel: false,
  reporter: "list",
  // A trace of a failed test holds what the test typed, the throwaway owner's credentials too.
  // test-results/ is ignored by Git, and the owner goes away with the stack.
  use: { trace: "retain-on-failure" },
  expect: {
    // Allow a little anti-aliasing noise between runs, never a changed layout.
    toHaveScreenshot: { maxDiffPixelRatio: 0.01 },
  },
  projects: [
    {
      name: "stack-setup",
      testMatch: /global\.setup\.ts/u,
      teardown: "stack-teardown",
    },
    {
      name: "stack-teardown",
      testMatch: /global\.teardown\.ts/u,
    },
    {
      name: "stack",
      testIgnore: /design\.spec\.ts/u,
      dependencies: ["stack-setup"],
      // Room for a test that waits for a TOTP step (e2e/stack.ts).
      timeout: 90_000,
      use: { ...devices["Desktop Chrome"], baseURL: STACK_ORIGIN, ignoreHTTPSErrors: true },
    },
    {
      name: "design",
      testMatch: /design\.spec\.ts/u,
      use: { ...devices["Desktop Chrome"], baseURL: DESIGN_ORIGIN },
    },
  ],
  webServer: {
    command: "pnpm exec vite --host 127.0.0.1 --port 5173 --strictPort",
    url: `${DESIGN_ORIGIN}/_design`,
    // Never test a dev server that something else started, maybe from another checkout.
    reuseExistingServer: false,
  },
});
