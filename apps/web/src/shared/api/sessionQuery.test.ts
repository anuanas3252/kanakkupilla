import { client, getSessionQueryKey } from "@kanakku/api-client";
import { QueryClient } from "@tanstack/react-query";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it } from "vitest";
import { resetAllStores } from "@/shared/stores/reset";
import { useSessionStore } from "@/shared/stores/session";
import { setUpMockServer } from "@/test/server";
import { configureApiClient } from "./client";
import { ApiProblem } from "./problem";
import { sessionQueryKey, sessionQueryOptions } from "./sessionQuery";

const server = setUpMockServer();

const SESSION = {
  absolute_expires_at: "2026-12-11T22:00:00Z",
  csrf_token: "csrf-token-for-test",
  login: "owner",
  session_id: "session-1",
  step_up_valid_until: null,
};

beforeEach(() => {
  resetAllStores();
  configureApiClient({ getCsrfToken: () => useSessionStore.getState().csrfToken });
});

describe("sessionQueryKey", () => {
  it("is the key the generated client builds for getSession", () => {
    expect(sessionQueryKey()).toEqual(getSessionQueryKey());
    expect(sessionQueryOptions().queryKey).toEqual(getSessionQueryKey());
    expect(client.getConfig().baseUrl).toBe(globalThis.location.origin);
    expect(sessionQueryKey()[0]).toMatchObject({ _id: "getSession", baseUrl: globalThis.location.origin });
  });
});

describe("sessionQueryOptions", () => {
  it("fetches the session and keeps its CSRF token in the session store, in memory", async () => {
    server.use(http.get("/api/v1/auth/session", () => HttpResponse.json(SESSION)));
    const queryClient = new QueryClient();

    const session = await queryClient.query({ ...sessionQueryOptions(), staleTime: "static" });

    expect(session).toEqual(SESSION);
    expect(useSessionStore.getState().csrfToken).toBe("csrf-token-for-test");
  });

  it("sends the CSRF token on a later command once the session was read", async () => {
    server.use(
      http.get("/api/v1/auth/session", () => HttpResponse.json(SESSION)),
      http.post("/api/v1/auth/sign-out", ({ request }) =>
        HttpResponse.json({ csrf: request.headers.get("X-CSRF-Token") }),
      ),
    );
    const queryClient = new QueryClient();
    await queryClient.query(sessionQueryOptions());

    const response = await client.post({ url: "/api/v1/auth/sign-out", throwOnError: true });

    expect(response.data).toEqual({ csrf: "csrf-token-for-test" });
  });

  it("rejects with an ApiProblem and leaves the store alone when the session is gone", async () => {
    server.use(
      http.get("/api/v1/auth/session", () =>
        HttpResponse.json(
          { type: "/problems/unauthenticated", title: "Sign in.", status: 401, code: "unauthenticated", correlation_id: "corr-1" },
          { status: 401, headers: { "Content-Type": "application/problem+json" } },
        ),
      ),
    );
    const queryClient = new QueryClient();

    const error = await queryClient.query({ ...sessionQueryOptions(), retry: false }).catch((cause: unknown) => cause);

    expect(error).toBeInstanceOf(ApiProblem);
    expect(error).toMatchObject({ status: 401, code: "unauthenticated" });
    expect(useSessionStore.getState().csrfToken).toBeNull();
  });
});
