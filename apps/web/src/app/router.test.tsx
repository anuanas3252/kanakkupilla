import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { App } from "./App";
import { router } from "./router";

it("serves the style guide at /_design in a development build", async () => {
  // Vitest runs with import.meta.env.DEV set, like `vite dev`. A production build drops the
  // route and its chunk, which the build check in the task plan confirms.
  expect(import.meta.env.DEV).toBe(true);
  router.history.push("/_design");

  const { container } = render(<App />);

  expect(await screen.findByRole("heading", { level: 1, name: "Style guide" })).toBeVisible();
  expect(container.querySelector("[data-design-guide]")).not.toBeNull();
});
