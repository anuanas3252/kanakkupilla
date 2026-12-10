import { act, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, beforeAll, beforeEach, describe, expect, it, type MockInstance, vi } from "vitest";
import { configureApiClient } from "@/shared/api/client";
import { sessionQueryOptions } from "@/shared/api/sessionQuery";
import { registerStream } from "@/shared/realtime/registry";
import { resetAllStores } from "@/shared/stores/reset";
import { useSessionStore } from "@/shared/stores/session";
import { SESSION_CHANNEL } from "@/shared/session/signOut";
import { setUpMockServer } from "@/test/server";
import { App } from "./App";
import { Providers } from "./providers";
import { queryClient } from "./queryClient";
import { router } from "./router";

const server = setUpMockServer();

const NOTIFICATIONS = 'section[aria-label^="Notifications"]';

// Other tabs of the same browser, as second BroadcastChannel objects.
const channels: BroadcastChannel[] = [];

function otherTab(): BroadcastChannel {
  const channel = new BroadcastChannel(SESSION_CHANNEL);
  channels.push(channel);
  return channel;
}

function sessionExpiredResponse() {
  return HttpResponse.json(
    {
      type: "/problems/unauthenticated",
      title: "Sign in.",
      status: 401,
      code: "unauthenticated",
      correlation_id: "corr-1",
    },
    { status: 401, headers: { "Content-Type": "application/problem+json" } },
  );
}

// The router is one module-level instance that keeps its location between tests, so each test
// mounts the app and then moves the router to the style guide, a page that exists in a
// development build.
async function renderStyleGuide() {
  const view = render(<App />);
  await act(async () => {
    await router.navigate({ to: "/_design" });
  });
  await waitFor(() => {
    expect(router.state.resolvedLocation?.pathname).toBe("/_design");
  });
  return view;
}

// The sign-in page is a route of a later task. Until it exists, the router warns that it found no
// route for the path that sign-out goes to. That warning is expected here, and any other is not.
const NOT_FOUND_WARNING = "A notFoundError was encountered";
let warn: MockInstance<typeof console.warn>;

beforeAll(() => {
  configureApiClient({ getCsrfToken: () => useSessionStore.getState().csrfToken });
});

beforeEach(() => {
  warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
});

afterEach(() => {
  const unexpected = warn.mock.calls.filter(([message]) => !String(message).includes(NOT_FOUND_WARNING));
  warn.mockRestore();
  expect(unexpected).toEqual([]);
  for (const channel of channels.splice(0)) {
    channel.close();
  }
  queryClient.clear();
  resetAllStores();
});

describe("Providers", () => {
  it("mounts the Toaster once, so every page can raise a toast", () => {
    render(
      <Providers>
        <p>A page</p>
      </Providers>,
    );

    expect(screen.getByText("A page")).toBeVisible();
    expect(document.querySelectorAll(NOTIFICATIONS)).toHaveLength(1);
  });

  it("leaves exactly one Toaster in the app, even on the style guide", async () => {
    await renderStyleGuide();

    expect(await screen.findByRole("heading", { level: 1, name: "Style guide" })).toBeVisible();
    expect(document.querySelectorAll(NOTIFICATIONS)).toHaveLength(1);
  });
});

describe("sign-out in another tab", () => {
  it("clears this tab and sends it to sign-in with the page it was on", async () => {
    await renderStyleGuide();
    const closeStream = vi.fn();
    registerStream(closeStream);
    useSessionStore.getState().setCsrfToken("csrf-token-for-test");
    queryClient.setQueryData(["ledger", "accounts"], { count: 3 });
    const heardBack = vi.fn();
    const other = otherTab();
    other.onmessage = heardBack;

    other.postMessage({ type: "signed-out", tab: "another-tab" });

    await waitFor(() => {
      expect(router.history.location.pathname).toBe("/sign-in");
    });
    expect(router.history.location.href).toBe("/sign-in?redirect=%2F_design");
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0);
    expect(useSessionStore.getState().csrfToken).toBeNull();
    expect(closeStream).toHaveBeenCalledTimes(1);
    // It does not announce the sign-out again. That would bounce between the tabs forever.
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(heardBack).not.toHaveBeenCalled();
  });

  it("reports a stream that fails to close, and still goes to sign-in", async () => {
    await renderStyleGuide();
    const reported: unknown[] = [];
    const onError = (event: ErrorEvent) => {
      event.preventDefault();
      reported.push(event.error);
    };
    window.addEventListener("error", onError);
    registerStream(() => {
      throw new Error("broken stream");
    });

    try {
      otherTab().postMessage({ type: "signed-out", tab: "another-tab" });
      await waitFor(() => {
        expect(router.history.location.pathname).toBe("/sign-in");
      });
    } finally {
      window.removeEventListener("error", onError);
    }

    expect(reported).toHaveLength(1);
    expect(reported[0]).toBeInstanceOf(AggregateError);
  });
});

describe("a 401 on the session query", () => {
  it("signs out here, tells the other tabs, and goes to sign-in with the page it was on", async () => {
    await renderStyleGuide();
    server.use(http.get("/api/v1/auth/session", sessionExpiredResponse));
    useSessionStore.getState().setCsrfToken("csrf-token-for-test");
    queryClient.setQueryData(["ledger", "accounts"], { count: 3 });
    const otherTabHeard = vi.fn();
    otherTab().onmessage = otherTabHeard;

    await expect(queryClient.query({ ...sessionQueryOptions(), staleTime: "static" })).rejects.toMatchObject({
      status: 401,
    });

    await waitFor(() => {
      expect(router.history.location.pathname).toBe("/sign-in");
    });
    expect(router.history.location.href).toBe("/sign-in?redirect=%2F_design");
    expect(queryClient.getQueryData(["ledger", "accounts"])).toBeUndefined();
    expect(useSessionStore.getState().csrfToken).toBeNull();
    await waitFor(() => {
      expect(otherTabHeard).toHaveBeenCalledTimes(1);
    });
  });

  it("does not retry the session query", async () => {
    await renderStyleGuide();
    let requests = 0;
    server.use(
      http.get("/api/v1/auth/session", () => {
        requests += 1;
        return sessionExpiredResponse();
      }),
    );

    await expect(queryClient.query({ ...sessionQueryOptions(), staleTime: "static" })).rejects.toMatchObject({
      status: 401,
    });

    expect(requests).toBe(1);
  });
});
