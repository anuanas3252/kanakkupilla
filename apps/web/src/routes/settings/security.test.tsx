import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { queryClient } from "@/app/queryClient";
import { router } from "@/app/router";
import { configureApiClient } from "@/shared/api/client";
import { SESSION_CHANNEL } from "@/shared/session/signOut";
import { resetAllStores } from "@/shared/stores/reset";
import { useSessionStore } from "@/shared/stores/session";
import { renderAppAt } from "@/test/renderApp";
import { SESSION, stepUpRequired } from "@/test/problemResponse";
import { setUpMockServer } from "@/test/server";

const server = setUpMockServer();

const CODES = [
  "aaaa-bbbb-cccc",
  "dddd-eeee-ffff",
  "gggg-hhhh-iiii",
  "jjjj-kkkk-llll",
  "mmmm-nnnn-oooo",
  "pppp-qqqq-rrrr",
  "ssss-tttt-uuuu",
  "vvvv-wwww-xxxx",
  "yyyy-zzzz-2222",
  "3333-4444-5555",
];

const SESSIONS = {
  items: [
    {
      session_id: SESSION.session_id,
      current: true,
      created_at: "2026-12-10T08:00:00Z",
      last_seen_at: "2026-12-10T09:00:00Z",
      user_agent_class: "desktop",
    },
  ],
};

function answerServer({ needsStepUp = false } = {}) {
  let steppedUp = !needsStepUp;
  server.use(
    http.get("/api/v1/auth/session", () => HttpResponse.json(SESSION)),
    http.get("/api/v1/auth/sessions", () => HttpResponse.json(SESSIONS)),
    http.post("/api/v1/auth/step-up", () => {
      steppedUp = true;
      return new HttpResponse(null, { status: 204 });
    }),
    http.post("/api/v1/auth/recovery-codes", () =>
      steppedUp ? HttpResponse.json({ codes: CODES }) : stepUpRequired(),
    ),
    http.post("/api/v1/auth/sign-out", () => new HttpResponse(null, { status: 204 })),
  );
}

async function showRecoveryCodes(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole("button", { name: "Make new recovery codes" }));
  await screen.findByText(CODES[0] ?? "");
}

const channels: BroadcastChannel[] = [];

beforeAll(() => {
  configureApiClient({ getCsrfToken: () => useSessionStore.getState().csrfToken });
});

beforeEach(() => {
  answerServer();
});

afterEach(() => {
  for (const channel of channels.splice(0)) {
    channel.close();
  }
  queryClient.clear();
  resetAllStores();
});

describe("the security settings page", () => {
  it("has one level-one heading and one card for each concern", async () => {
    await renderAppAt("/settings/security");

    const main = await screen.findByRole("main");
    expect(await within(main).findByRole("heading", { level: 1, name: "Security" })).toBeVisible();
    expect(within(main).getAllByRole("heading", { level: 1 })).toHaveLength(1);
    const cards = within(main)
      .getAllByRole("heading", { level: 2 })
      .map((heading) => heading.textContent);
    expect(cards).toEqual(["Sessions", "Password", "Recovery codes", "Authenticator app"]);
  });

  it("offers sign-out in the page header", async () => {
    await renderAppAt("/settings/security");

    const banner = (await screen.findByRole("heading", { level: 1, name: "Security" })).closest("header");
    expect(banner).not.toBeNull();
    expect(within(banner as HTMLElement).getByRole("button", { name: "Sign out" })).toBeVisible();
  });

  it("opens one step-up dialog for the page when a credential change needs it", async () => {
    answerServer({ needsStepUp: true });
    const user = userEvent.setup();
    await renderAppAt("/settings/security");

    await user.click(await screen.findByRole("button", { name: "Make new recovery codes" }));

    expect(await screen.findAllByRole("dialog")).toHaveLength(1);
    expect(screen.getByRole("dialog", { name: "Confirm it is you" })).toBeVisible();
  });

  it("mounts one Toaster", async () => {
    await renderAppAt("/settings/security");
    await screen.findByRole("heading", { level: 1, name: "Security" });

    expect(document.querySelectorAll('section[aria-label^="Notifications"]')).toHaveLength(1);
  });
});

describe("recovery codes and sign-out", () => {
  it("are gone from the page and from the caches after the owner signs out", async () => {
    const user = userEvent.setup();
    await renderAppAt("/settings/security");
    await showRecoveryCodes(user);

    await user.click(screen.getByRole("button", { name: "Sign out" }));

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/sign-in");
    });
    expect(document.body.textContent).not.toContain("aaaa-bbbb-cccc");
    expect(queryClient.getMutationCache().getAll()).toHaveLength(0);
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0);
    expect(useSessionStore.getState().csrfToken).toBeNull();
  });

  it("are gone when another tab signs out", async () => {
    const user = userEvent.setup();
    await renderAppAt("/settings/security");
    await showRecoveryCodes(user);
    const otherTab = new BroadcastChannel(SESSION_CHANNEL);
    channels.push(otherTab);

    act(() => {
      otherTab.postMessage({ type: "signed-out", tab: "another-tab" });
    });

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/sign-in");
    });
    expect(document.body.textContent).not.toContain("aaaa-bbbb-cccc");
    expect(queryClient.getMutationCache().getAll()).toHaveLength(0);
  });

  it("never reach browser storage, the URL or the history state", async () => {
    const setItem = vi.spyOn(Storage.prototype, "setItem");
    const user = userEvent.setup();
    await renderAppAt("/settings/security");
    await showRecoveryCodes(user);

    expect(setItem).not.toHaveBeenCalled();
    expect(document.cookie).toBe("");
    expect(globalThis.location.href).not.toContain("aaaa");
    expect(JSON.stringify(globalThis.history.state)).not.toContain("aaaa");
    expect(JSON.stringify(router.state.location)).not.toContain("aaaa");
    setItem.mockRestore();
  });
});
