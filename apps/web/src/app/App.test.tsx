import { render, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import { App } from "./App";
import { router } from "./router";

it("mounts the router inside the providers and resolves the root route", async () => {
  render(<App />);
  await waitFor(() => {
    expect(router.state.resolvedLocation?.pathname).toBe("/");
  });
  expect(router.state.status).toBe("idle");
  expect(router.state.matches).toHaveLength(1);
});
