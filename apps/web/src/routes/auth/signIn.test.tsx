import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { App } from "@/app/App";
import { queryClient } from "@/app/queryClient";
import { router } from "@/app/router";
import { configureApiClient } from "@/shared/api/client";
import { resetAllStores } from "@/shared/stores/reset";
import { useSessionStore } from "@/shared/stores/session";
import { setUpMockServer } from "@/test/server";
import { signInSearchSchema } from "./signIn";

const server = setUpMockServer();

const SESSION = {
  absolute_expires_at: "2026-12-11T22:00:00Z",
  csrf_token: "csrf-token-for-test",
  login: "owner",
  session_id: "0198f0a0-0000-7000-8000-000000000001",
  step_up_valid_until: null,
};

beforeAll(() => {
  configureApiClient({ getCsrfToken: () => useSessionStore.getState().csrfToken });
});

afterEach(() => {
  queryClient.clear();
  resetAllStores();
});

describe("signInSearchSchema", () => {
  it("keeps the raw redirect string, whatever it holds", () => {
    expect(signInSearchSchema.parse({ redirect: "/accounts?tab=cash" })).toEqual({ redirect: "/accounts?tab=cash" });
    // Nothing is trusted at parse time. The form applies safeRedirect when it navigates.
    expect(signInSearchSchema.parse({ redirect: "//evil.com" })).toEqual({ redirect: "//evil.com" });
  });

  it("takes a search with no redirect", () => {
    expect(signInSearchSchema.parse({})).toEqual({});
  });

  it.each([42, true, null, ["/a", "/b"], { path: "/a" }])("drops a redirect that is not a string: %j", (redirect) => {
    expect(signInSearchSchema.parse({ redirect })).toEqual({});
  });
});

// The router is one module-level instance that keeps its location between tests, and it takes a
// location from the history only after the app is mounted. So each test mounts the app first and
// then moves the history to the URL.
async function renderAt(href: string) {
  const view = render(<App />);
  act(() => {
    router.history.push(href);
  });
  await waitFor(() => {
    expect(router.state.status).toBe("idle");
    expect(router.state.location.href).toBe(href);
  });
  return view;
}

describe("the /sign-in route", () => {
  it("shows the sign-in page with a level-one heading and the form", async () => {
    await renderAt("/sign-in");

    expect(await screen.findByRole("heading", { level: 1, name: "Sign in" })).toBeVisible();
    expect(screen.getByRole("form", { name: "Sign in" })).toBeVisible();
    expect(screen.getByLabelText("Login")).toBeVisible();
  });

  it("still shows the page when the redirect in the URL is not a string", async () => {
    await renderAt("/sign-in?redirect=42");

    expect(await screen.findByRole("heading", { level: 1, name: "Sign in" })).toBeVisible();
    expect(router.state.location.pathname).toBe("/sign-in");
  });

  it("signs in and goes to the page named by the redirect in the URL", async () => {
    server.use(http.post("/api/v1/auth/sign-in", () => HttpResponse.json(SESSION)));
    const user = userEvent.setup();
    await renderAt("/sign-in?redirect=%2F_design");

    await user.type(await screen.findByLabelText("Login"), "owner");
    await user.type(screen.getByLabelText("Password"), "not-a-real-password");
    await user.type(screen.getByLabelText("Authenticator code"), "123456{Enter}");

    expect(await screen.findByRole("heading", { level: 1, name: "Style guide" })).toBeVisible();
    expect(router.state.location.pathname).toBe("/_design");
    expect(router.state.location.href).toBe("/_design");
    expect(useSessionStore.getState().csrfToken).toBe("csrf-token-for-test");
  });
});
