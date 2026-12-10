import { screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { configureApiClient } from "@/shared/api/client";
import { registerStream } from "@/shared/realtime/registry";
import { SESSION_CHANNEL } from "@/shared/session/signOut";
import { resetAllStores } from "@/shared/stores/reset";
import { useSessionStore } from "@/shared/stores/session";
import { problemResponse } from "@/test/problemResponse";
import { renderFeature } from "@/test/renderFeature";
import { setUpMockServer } from "@/test/server";
import { SignOutButton } from "./SignOutButton";

const server = setUpMockServer();

const SIGN_OUT = "/api/v1/auth/sign-out";

// Other tabs of the same browser, as second BroadcastChannel objects.
const channels: BroadcastChannel[] = [];

function otherTab(): { heard: unknown[] } {
  const heard: unknown[] = [];
  const channel = new BroadcastChannel(SESSION_CHANNEL);
  channel.onmessage = (event: MessageEvent<unknown>) => {
    heard.push(event.data);
  };
  channels.push(channel);
  return { heard };
}

function answerSignOut(respond: () => Response = () => new HttpResponse(null, { status: 204 })) {
  const log = { posts: 0, csrf: [] as (string | null)[] };
  server.use(
    http.post(SIGN_OUT, ({ request }) => {
      log.posts += 1;
      log.csrf.push(request.headers.get("X-CSRF-Token"));
      return respond();
    }),
  );
  return log;
}

async function renderButton() {
  const view = await renderFeature(<SignOutButton />);
  view.queryClient.setQueryData(["ledger", "accounts"], { count: 3 });
  return view;
}

const button = () => screen.getByRole("button", { name: "Sign out" });

beforeAll(() => {
  configureApiClient({ getCsrfToken: () => useSessionStore.getState().csrfToken });
});

beforeEach(() => {
  useSessionStore.getState().setCsrfToken("csrf-token-for-test");
});

afterEach(() => {
  vi.restoreAllMocks();
  for (const channel of channels.splice(0)) {
    channel.close();
  }
  resetAllStores();
});

describe("SignOutButton", () => {
  it("posts sign-out, clears local state, broadcasts, and navigates to /sign-in", async () => {
    const log = answerSignOut();
    const closeStream = vi.fn();
    registerStream(closeStream);
    const { heard } = otherTab();
    const { user, queryClient, router } = await renderButton();

    await user.click(button());

    await waitFor(() => {
      expect(router.state.location.href).toBe("/sign-in");
    });
    expect(log.posts).toBe(1);
    expect(log.csrf).toEqual(["csrf-token-for-test"]);
    expect(queryClient.getQueryData(["ledger", "accounts"])).toBeUndefined();
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0);
    expect(useSessionStore.getState().csrfToken).toBeNull();
    expect(closeStream).toHaveBeenCalledTimes(1);
    await waitFor(() => {
      expect(heard).toHaveLength(1);
    });
    expect(heard[0]).toMatchObject({ type: "signed-out" });
  });

  it("goes to plain sign-in, with no page to come back to", async () => {
    answerSignOut();
    const { user, router } = await renderButton();

    await user.click(button());

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/sign-in");
    });
    expect(router.state.location.search).toEqual({});
  });

  it.each([
    ["a server error", () => problemResponse(500, "unexpected_error")],
    ["maintenance", () => problemResponse(503, "unavailable", {}, { "Retry-After": "60" })],
    ["a session that ended already", () => problemResponse(401, "unauthenticated")],
    ["a network failure", () => HttpResponse.error()],
    ["a page that is not an API answer", () => new HttpResponse("<html></html>", { status: 502 })],
  ])("still signs out here, broadcasts, and navigates when the request ends in %s", async (_name, respond) => {
    answerSignOut(respond);
    const { heard } = otherTab();
    const { user, queryClient, router } = await renderButton();

    await user.click(button());

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/sign-in");
    });
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0);
    expect(useSessionStore.getState().csrfToken).toBeNull();
    await waitFor(() => {
      expect(heard).toHaveLength(1);
    });
  });

  it("still goes to sign-in when a step of the local sign-out fails, and reports it", async () => {
    answerSignOut();
    registerStream(() => {
      throw new Error("broken stream");
    });
    const reported: unknown[] = [];
    const onError = (event: ErrorEvent) => {
      event.preventDefault();
      reported.push(event.error);
    };
    window.addEventListener("error", onError);
    const { user, queryClient, router } = await renderButton();

    try {
      await user.click(button());
      await waitFor(() => {
        expect(router.state.location.pathname).toBe("/sign-in");
      });
    } finally {
      window.removeEventListener("error", onError);
    }

    expect(queryClient.getQueryCache().getAll()).toHaveLength(0);
    expect(reported).toHaveLength(1);
    expect(reported[0]).toBeInstanceOf(AggregateError);
  });

  it("sends one request when it is pressed twice", async () => {
    let release: () => void = () => undefined;
    const held = new Promise<void>((resolve) => {
      release = resolve;
    });
    const log = answerSignOut();
    server.use(
      http.post(SIGN_OUT, async () => {
        log.posts += 1;
        await held;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const { user, router } = await renderButton();

    await user.dblClick(button());
    release();

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/sign-in");
    });
    expect(log.posts).toBe(1);
  });

  it("asks for nothing more after it signed out", async () => {
    answerSignOut();
    const { user, router } = await renderButton();

    await user.click(button());

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/sign-in");
    });
    // The mock server fails a test on any request with no handler, so a late request would show here.
    await new Promise((resolve) => setTimeout(resolve, 50));
  });
});
