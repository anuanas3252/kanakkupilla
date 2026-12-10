import { screen, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { queryClient } from "@/app/queryClient";
import { configureApiClient } from "@/shared/api/client";
import { resetAllStores } from "@/shared/stores/reset";
import { useSessionStore } from "@/shared/stores/session";
import { renderAppAt } from "@/test/renderApp";
import { SESSION } from "@/test/problemResponse";
import { setUpMockServer } from "@/test/server";

const server = setUpMockServer();

beforeAll(() => {
  configureApiClient({ getCsrfToken: () => useSessionStore.getState().csrfToken });
});

afterEach(() => {
  queryClient.clear();
  resetAllStores();
});

describe("the Today page", () => {
  it("is a placeholder with one empty state and one action that links to the security settings", async () => {
    server.use(http.get("/api/v1/auth/session", () => HttpResponse.json(SESSION)));

    await renderAppAt("/");

    const main = await screen.findByRole("main");
    expect(within(main).getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(within(main).getByRole("heading", { level: 1, name: "Today" })).toBeVisible();
    // One empty state: one sentence and one action, which is a link in the main landmark.
    expect(within(main).getAllByRole("link")).toHaveLength(1);
    const action = within(main).getByRole("link", { name: "Open security settings" });
    expect(action).toHaveAttribute("href", "/settings/security");
    expect(main.querySelectorAll("p")).toHaveLength(1);
  });
});
