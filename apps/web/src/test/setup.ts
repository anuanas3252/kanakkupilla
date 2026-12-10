import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// jsdom has no layout and logs "Not implemented" for scrolling. The router scrolls on navigation.
// Test files that opt into the node environment have no window.
if ("window" in globalThis) {
  window.scrollTo = () => undefined;
}

// Testing Library cleans up by itself only when Vitest globals are on. They are off here.
afterEach(() => {
  cleanup();
});
