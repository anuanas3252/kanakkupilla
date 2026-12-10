import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll } from "vitest";

// One MSW server for the tests that need the network. It fails a test on any request that has no
// handler, so a test never reaches a real host (TEST 2: no test touches the network).
export const server = setupServer();

// Call once at the top of a test file. It starts the server before the tests, drops the
// per-test handlers after each one, and stops the server after the last.
export function setUpMockServer(): typeof server {
  beforeAll(() => {
    server.listen({ onUnhandledFrame: "error" });
  });
  afterEach(() => {
    server.resetHandlers();
  });
  afterAll(() => {
    server.close();
  });
  return server;
}
