import { render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, beforeAll, expect, it } from "vitest";
import { configureApiClient } from "@/shared/api/client";
import { resetAllStores } from "@/shared/stores/reset";
import { useSessionStore } from "@/shared/stores/session";
import { SESSION } from "@/test/problemResponse";
import { setUpMockServer } from "@/test/server";
import { App } from "./App";
import { queryClient } from "./queryClient";
import { router } from "./router";

const server = setUpMockServer();

beforeAll(() => {
  configureApiClient({ getCsrfToken: () => useSessionStore.getState().csrfToken });
});

afterEach(() => {
  queryClient.clear();
  resetAllStores();
});

it("mounts the router inside the providers and resolves the start page for a signed-in owner", async () => {
  server.use(http.get("/api/v1/auth/session", () => HttpResponse.json(SESSION)));

  render(<App />);

  await waitFor(() => {
    expect(router.state.resolvedLocation?.pathname).toBe("/");
  });
  expect(router.state.status).toBe("idle");
  expect(await screen.findByRole("heading", { level: 1, name: "Today" })).toBeVisible();
});
