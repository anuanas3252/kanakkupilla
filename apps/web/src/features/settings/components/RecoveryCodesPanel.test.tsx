import { listSessionsQueryKey } from "@kanakku/api-client";
import { act, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { configureApiClient } from "@/shared/api/client";
import { resetAllStores } from "@/shared/stores/reset";
import { useSessionStore } from "@/shared/stores/session";
import { problemResponse, stepUpRequired } from "@/test/problemResponse";
import { renderFeature } from "@/test/renderFeature";
import { setUpMockServer } from "@/test/server";
import { StepUpProvider } from "../useStepUp";
import { RecoveryCodesPanel } from "./RecoveryCodesPanel";

const server = setUpMockServer();

const CODES_URL = "/api/v1/auth/recovery-codes";
const STEP_UP_URL = "/api/v1/auth/step-up";

const CODES = [
  "abcd-efgh-ijkl",
  "mnop-qrst-uvwx",
  "yzab-cdef-ghij",
  "klmn-opqr-stuv",
  "wxyz-2345-6723",
  "4567-abab-cdcd",
  "efef-ghgh-ijij",
  "klkl-mnmn-opop",
  "qrqr-stst-uvuv",
  "wxwx-yzyz-2323",
];

function renderPanel() {
  return renderFeature(
    <StepUpProvider>
      <RecoveryCodesPanel />
    </StepUpProvider>,
  );
}

function answerCodes(...responses: (() => Response)[]) {
  const log = { requests: 0, csrf: [] as (string | null)[] };
  server.use(
    http.post(CODES_URL, ({ request }) => {
      log.csrf.push(request.headers.get("X-CSRF-Token"));
      const respond = responses[Math.min(log.requests, responses.length - 1)];
      log.requests += 1;
      return (respond ?? (() => HttpResponse.json({ codes: CODES })))();
    }),
  );
  return log;
}

const withCodes = (codes: string[] = CODES) => () => HttpResponse.json({ codes }, { headers: { "Cache-Control": "no-store" } });

function stubClipboard(writeText: (text: string) => Promise<void>) {
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
}

function removeClipboard() {
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: undefined });
}

const start = () => screen.getByRole("button", { name: "Make new recovery codes" });

beforeAll(() => {
  configureApiClient({ getCsrfToken: () => useSessionStore.getState().csrfToken });
});

afterEach(() => {
  vi.restoreAllMocks();
  removeClipboard();
  resetAllStores();
});

describe("RecoveryCodesPanel", () => {
  it("shows codes once with copy, and they are gone after closing", async () => {
    useSessionStore.getState().setCsrfToken("csrf-token-for-test");
    const log = answerCodes(withCodes());
    const writeText = vi.fn<(text: string) => Promise<void>>(() => Promise.resolve());
    const { user, queryClient } = await renderPanel();
    stubClipboard(writeText);
    queryClient.setQueryData(listSessionsQueryKey(), { items: [] });

    await user.click(start());

    const list = await screen.findByRole("list", { name: "Recovery codes" });
    const shown = within(list)
      .getAllByRole("listitem")
      .map((item) => item.textContent);
    expect(shown).toEqual(CODES);
    expect(log.csrf).toEqual(["csrf-token-for-test"]);
    // A plain warning that the codes are shown once.
    expect(screen.getByRole("alert")).toHaveTextContent("Save these codes now");
    expect(screen.getByRole("alert")).toHaveTextContent("They are shown once.");
    // Other sessions ended on the server, so the list of sessions is stale.
    expect(queryClient.getQueryState(listSessionsQueryKey())?.isInvalidated).toBe(true);

    await user.click(screen.getByRole("button", { name: "Copy codes" }));

    expect(writeText).toHaveBeenCalledTimes(1);
    expect(writeText).toHaveBeenCalledWith(CODES.join("\n"));
    expect(await screen.findByText("Copied")).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Done" }));

    expect(screen.queryByRole("list", { name: "Recovery codes" })).toBeNull();
    for (const code of CODES) {
      expect(document.body.textContent).not.toContain(code);
    }
    expect(start()).toBeVisible();
    // They are not kept in a cache either, once the panel has let go of them.
    await waitFor(() => {
      expect(queryClient.getMutationCache().getAll()).toHaveLength(0);
    });
    expect(JSON.stringify(queryClient.getQueryCache().getAll().map((query) => query.state.data))).not.toContain(CODES[0]);
  });

  it("announces Copied in a status region, without the codes", async () => {
    answerCodes(withCodes());
    const { user } = await renderPanel();
    stubClipboard(() => Promise.resolve());
    await user.click(start());
    await screen.findByRole("list", { name: "Recovery codes" });

    await user.click(screen.getByRole("button", { name: "Copy codes" }));

    const region = await screen.findByText("Copied");
    expect(region).toHaveAttribute("role", "status");
    expect(region.textContent).toBe("Copied");
    for (const code of CODES) {
      expect(region.textContent).not.toContain(code);
    }
  });

  it("works without a clipboard: the copy button says so, and nothing throws", async () => {
    answerCodes(withCodes());
    const { user } = await renderPanel();
    removeClipboard();
    await user.click(start());
    await screen.findByRole("list", { name: "Recovery codes" });

    await user.click(screen.getByRole("button", { name: "Copy codes" }));

    expect(await screen.findByText("Could not copy. Select the text and copy it by hand.")).toBeVisible();
    // The codes stay on screen to copy by hand.
    expect(screen.getByText(CODES[0] ?? "")).toBeVisible();
  });

  it("says so when the clipboard refuses", async () => {
    answerCodes(withCodes());
    const { user } = await renderPanel();
    stubClipboard(() => Promise.reject(new Error("denied")));
    await user.click(start());
    await screen.findByRole("list", { name: "Recovery codes" });

    await user.click(screen.getByRole("button", { name: "Copy codes" }));

    expect(await screen.findByText("Could not copy. Select the text and copy it by hand.")).toBeVisible();
  });

  it("renders the codes as text, never as markup", async () => {
    const hostile = ["<b>bold</b>", "<img src=x onerror=alert(1)>"];
    answerCodes(withCodes(hostile));
    const { user, container } = await renderPanel();

    await user.click(start());

    expect(await screen.findByText("<b>bold</b>")).toBeVisible();
    expect(container.querySelector("b")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
  });

  it("holds the codes in the panel only: not in storage, cookies, the URL, the history state or a query", async () => {
    const setItem = vi.spyOn(Storage.prototype, "setItem");
    answerCodes(withCodes());
    const { user, queryClient } = await renderPanel();

    await user.click(start());
    await screen.findByRole("list", { name: "Recovery codes" });

    expect(setItem).not.toHaveBeenCalled();
    expect(document.cookie).toBe("");
    expect(globalThis.location.href).not.toContain("abcd");
    expect(JSON.stringify(globalThis.history.state)).not.toContain("abcd");
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0);
  });

  it("lets go of the codes when the panel goes away", async () => {
    answerCodes(withCodes());
    const { user, queryClient, unmount } = await renderPanel();
    await user.click(start());
    await screen.findByRole("list", { name: "Recovery codes" });
    expect(queryClient.getMutationCache().getAll()).toHaveLength(1);

    unmount();

    await waitFor(() => {
      expect(queryClient.getMutationCache().getAll()).toHaveLength(0);
    });
  });

  it("is forgotten when the session ends, before the page moves on", async () => {
    answerCodes(withCodes());
    const { user, queryClient } = await renderPanel();
    await user.click(start());
    await screen.findByRole("list", { name: "Recovery codes" });
    const { signOutLocally } = await import("@/shared/session/signOut");

    act(() => {
      signOutLocally(queryClient);
    });

    expect(queryClient.getMutationCache().getAll()).toHaveLength(0);
  });

  it("asks for a step-up when the API requires it, and shows the codes after one more request", async () => {
    const log = answerCodes(stepUpRequired, withCodes());
    server.use(http.post(STEP_UP_URL, () => new HttpResponse(null, { status: 204 })));
    const { user } = await renderPanel();

    await user.click(start());
    await screen.findByRole("dialog", { name: "Confirm it is you" });
    // No error shows behind the dialog, and the codes are not shown yet.
    expect(screen.queryByRole("list", { name: "Recovery codes" })).toBeNull();
    await user.type(screen.getByLabelText("Password"), "not-a-real-password");
    await user.type(screen.getByLabelText("Authenticator code"), "123456");
    await user.click(screen.getByRole("button", { name: "Confirm" }));

    expect(await screen.findByRole("list", { name: "Recovery codes" })).toBeVisible();
    expect(log.requests).toBe(2);
  });

  it("shows nothing and keeps the button when the owner cancels the step-up", async () => {
    const log = answerCodes(stepUpRequired);
    const { user } = await renderPanel();

    await user.click(start());
    await screen.findByRole("dialog");
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    expect(log.requests).toBe(1);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByRole("list", { name: "Recovery codes" })).toBeNull();
    expect(start()).toHaveFocus();
  });

  it("says something went wrong for a failure, and shows no codes", async () => {
    answerCodes(() => problemResponse(500, "unexpected_error", { title: "Words from the server" }));
    const { user } = await renderPanel();

    await user.click(start());

    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong. Try again.");
    expect(document.body.textContent).not.toContain("Words from the server");
    expect(start()).toBeEnabled();
  });

  it("shows the wait when the API throttles the request", async () => {
    answerCodes(() => problemResponse(429, "rate_limited", {}, { "Retry-After": "9" }));
    const { user } = await renderPanel();

    await user.click(start());

    expect(await screen.findByRole("alert")).toHaveTextContent("Too many attempts. Try again in 9 seconds.");
  });

  it("makes no second request when the button is pressed twice", async () => {
    const log = answerCodes(withCodes());
    const { user } = await renderPanel();

    await user.dblClick(start());

    await screen.findByRole("list", { name: "Recovery codes" });
    expect(log.requests).toBe(1);
  });

  it("explains what new codes do before the owner asks for them", async () => {
    await renderPanel();

    expect(screen.getByRole("heading", { level: 2, name: "Recovery codes" })).toBeVisible();
    expect(screen.getByText(/Each code works once\./u)).toBeVisible();
    expect(screen.getByText(/replace the old ones and sign out your other devices/u)).toBeVisible();
    expect(screen.queryByRole("list", { name: "Recovery codes" })).toBeNull();
  });
});
