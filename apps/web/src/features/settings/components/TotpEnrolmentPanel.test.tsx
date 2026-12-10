import { listSessionsQueryKey } from "@kanakku/api-client";
import { screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { configureApiClient } from "@/shared/api/client";
import { resetAllStores } from "@/shared/stores/reset";
import { useSessionStore } from "@/shared/stores/session";
import { problemResponse, stepUpRequired, unauthenticated } from "@/test/problemResponse";
import { renderFeature } from "@/test/renderFeature";
import { setUpMockServer } from "@/test/server";
import { StepUpProvider } from "../useStepUp";
import { TotpEnrolmentPanel } from "./TotpEnrolmentPanel";

const server = setUpMockServer();

const START_URL = "/api/v1/auth/totp/enrolments";
const ENROLMENT_ID = "0198f0a0-0000-7000-8000-0000000000aa";
const CONFIRM_URL = `/api/v1/auth/totp/enrolments/${ENROLMENT_ID}/confirm`;
const STEP_UP_URL = "/api/v1/auth/step-up";

const SECRET = "SECRET-FOR-TEST";
const URI = "otpauth://totp/Kanakkupilla:owner?secret=SECRET-FOR-TEST&issuer=Kanakkupilla";

const ENROLMENT = {
  enrolment_id: ENROLMENT_ID,
  secret: SECRET,
  provisioning_uri: URI,
  expires_at: "2026-12-10T12:10:00Z",
};

const startedWith = (view: Record<string, unknown> = ENROLMENT) => () =>
  HttpResponse.json(view, { status: 201, headers: { "Cache-Control": "no-store" } });

function answerStart(...responses: (() => Response)[]) {
  const log = { starts: 0 };
  server.use(
    http.post(START_URL, () => {
      const respond = responses[Math.min(log.starts, responses.length - 1)];
      log.starts += 1;
      return (respond ?? startedWith())();
    }),
  );
  return log;
}

// Answers each confirm with the next of `responses`, and records the body and CSRF header.
function answerConfirm(...responses: (() => Response)[]) {
  const log = { bodies: [] as unknown[], csrf: [] as (string | null)[] };
  server.use(
    http.post(CONFIRM_URL, async ({ request }) => {
      log.bodies.push(await request.json());
      log.csrf.push(request.headers.get("X-CSRF-Token"));
      const respond = responses[Math.min(log.bodies.length - 1, responses.length - 1)];
      return (respond ?? (() => new HttpResponse(null, { status: 204 })))();
    }),
  );
  return log;
}

const confirmed = () => new HttpResponse(null, { status: 204 });

function renderPanel() {
  return renderFeature(
    <StepUpProvider>
      <TotpEnrolmentPanel />
    </StepUpProvider>,
  );
}

type User = Awaited<ReturnType<typeof renderFeature>>["user"];

async function startEnrolment(user: User) {
  await user.click(screen.getByRole("button", { name: "Set up a new authenticator" }));
  await screen.findByText(SECRET);
}

async function confirmWith(user: User, code = "123456") {
  await user.type(screen.getByLabelText("Code from your authenticator"), code);
  await user.click(screen.getByRole("button", { name: "Confirm new authenticator" }));
}

// user-event puts its own clipboard on the navigator when a test sets it up, so a test replaces or
// removes the clipboard after it rendered.
function stubClipboard(writeText: (text: string) => Promise<void>) {
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
}

function removeClipboard() {
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: undefined });
}

beforeAll(() => {
  configureApiClient({ getCsrfToken: () => useSessionStore.getState().csrfToken });
});

afterEach(() => {
  vi.restoreAllMocks();
  resetAllStores();
});

describe("TotpEnrolmentPanel", () => {
  it("shows the secret and URI as text and confirms with a code", async () => {
    useSessionStore.getState().setCsrfToken("csrf-token-for-test");
    answerStart();
    const confirm = answerConfirm(confirmed);
    const { user, queryClient, container } = await renderPanel();
    queryClient.setQueryData(listSessionsQueryKey(), { items: [] });

    await startEnrolment(user);

    // Text only: no link to the otpauth URI, no image, no QR code in M0.
    expect(screen.getByText(SECRET)).toBeVisible();
    expect(screen.getByText(URI)).toBeVisible();
    expect(container.querySelector("a")).toBeNull();
    expect(container.querySelector('[href^="otpauth"]')).toBeNull();
    expect(container.querySelector("img, canvas, svg:not([aria-hidden])")).toBeNull();
    expect(screen.getByText(/shown once/u)).toBeVisible();

    await confirmWith(user, "654321");

    expect(await screen.findByText("Authenticator replaced. Your other devices were signed out.")).toBeVisible();
    expect(confirm.bodies).toEqual([{ totp_code: "654321" }]);
    expect(confirm.csrf).toEqual(["csrf-token-for-test"]);
    // The secret and the URI leave the page, and the sessions list is stale.
    expect(screen.queryByText(SECRET)).toBeNull();
    expect(screen.queryByText(URI)).toBeNull();
    expect(document.body.textContent).not.toContain(SECRET);
    expect(screen.getByRole("button", { name: "Set up a new authenticator" })).toBeVisible();
    expect(queryClient.getQueryState(listSessionsQueryKey())?.isInvalidated).toBe(true);
    await waitFor(() => {
      expect(queryClient.getMutationCache().getAll()).toHaveLength(0);
    });
  });

  it("copies the secret and the URI, and announces Copied without them", async () => {
    answerStart();
    const writeText = vi.fn<(text: string) => Promise<void>>(() => Promise.resolve());
    const { user } = await renderPanel();
    stubClipboard(writeText);
    await startEnrolment(user);

    await user.click(screen.getByRole("button", { name: "Copy secret key" }));
    expect(writeText).toHaveBeenLastCalledWith(SECRET);
    expect(await screen.findByText("Copied")).toHaveAttribute("role", "status");

    await user.click(screen.getByRole("button", { name: "Copy setup link" }));
    expect(writeText).toHaveBeenLastCalledWith(URI);
    expect(screen.getAllByText("Copied")[0]?.textContent).toBe("Copied");
  });

  it("works without a clipboard", async () => {
    answerStart();
    const { user } = await renderPanel();
    removeClipboard();
    await startEnrolment(user);

    await user.click(screen.getByRole("button", { name: "Copy secret key" }));

    expect(await screen.findByText("Could not copy. Select the text and copy it by hand.")).toBeVisible();
    expect(screen.getByText(SECRET)).toBeVisible();
  });

  it("tells the owner when the setup expires, as text", async () => {
    answerStart();
    const { user } = await renderPanel();

    await startEnrolment(user);

    expect(screen.getByText(/expires/u)).toHaveTextContent("10 Dec 2026");
    expect(document.querySelector("time")).toHaveAttribute("datetime", ENROLMENT.expires_at);
  });

  it("keeps the setup open and clears the code when the code is wrong", async () => {
    answerStart();
    const confirm = answerConfirm(unauthenticated, confirmed);
    const { user } = await renderPanel();
    await startEnrolment(user);

    await confirmWith(user, "111111");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "That code did not match. Check the key in your app and try again.",
    );
    expect(screen.getByText(SECRET)).toBeVisible();
    expect(screen.getByLabelText("Code from your authenticator")).toHaveValue("");
    expect(screen.getByLabelText("Code from your authenticator")).toHaveFocus();

    await confirmWith(user, "222222");

    expect(await screen.findByText("Authenticator replaced. Your other devices were signed out.")).toBeVisible();
    expect(confirm.bodies).toEqual([{ totp_code: "111111" }, { totp_code: "222222" }]);
  });

  it.each([
    [404, "not_found", "This setup is no longer available. Start again."],
    [409, "enrolment_expired", "This setup expired. Start again."],
  ])("drops the secret and says to start again on a %i", async (status, code, message) => {
    answerStart();
    answerConfirm(() => problemResponse(status, code));
    const { user } = await renderPanel();
    await startEnrolment(user);

    await confirmWith(user);

    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(screen.queryByText(SECRET)).toBeNull();
    expect(screen.queryByText(URI)).toBeNull();
    expect(screen.getByRole("button", { name: "Set up a new authenticator" })).toBeEnabled();
  });

  it("shows the wait and keeps the secret when the API throttles the confirm", async () => {
    answerStart();
    answerConfirm(() => problemResponse(429, "rate_limited", {}, { "Retry-After": "40" }));
    const { user } = await renderPanel();
    await startEnrolment(user);

    await confirmWith(user);

    expect(await screen.findByRole("alert")).toHaveTextContent("Too many attempts. Try again in 40 seconds.");
    expect(screen.getByText(SECRET)).toBeVisible();
  });

  it("sends nothing when the code is not six digits", async () => {
    answerStart();
    const confirm = answerConfirm(confirmed);
    const { user } = await renderPanel();
    await startEnrolment(user);

    await confirmWith(user, "12345");

    expect(await screen.findByText("Enter the 6 digits from your authenticator app.")).toBeVisible();
    expect(confirm.bodies).toHaveLength(0);
  });

  it("takes a code with a space, as an authenticator app shows it", async () => {
    answerStart();
    const confirm = answerConfirm(confirmed);
    const { user } = await renderPanel();
    await startEnrolment(user);

    await confirmWith(user, "123 456");

    await waitFor(() => {
      expect(confirm.bodies).toEqual([{ totp_code: "123456" }]);
    });
  });

  it("drops the secret when the owner cancels", async () => {
    answerStart();
    const { user } = await renderPanel();
    await startEnrolment(user);

    await user.click(screen.getByRole("button", { name: "Cancel" }));

    expect(screen.queryByText(SECRET)).toBeNull();
    expect(screen.queryByText(URI)).toBeNull();
    expect(document.body.textContent).not.toContain("SECRET-FOR-TEST");
    expect(screen.getByRole("button", { name: "Set up a new authenticator" })).toHaveFocus();
  });

  it("holds the secret in the panel only, and lets go of it when the panel goes away", async () => {
    const setItem = vi.spyOn(Storage.prototype, "setItem");
    answerStart();
    const { user, queryClient, unmount } = await renderPanel();
    await startEnrolment(user);

    expect(setItem).not.toHaveBeenCalled();
    expect(document.cookie).toBe("");
    expect(globalThis.location.href).not.toContain("SECRET");
    expect(JSON.stringify(globalThis.history.state)).not.toContain("SECRET");
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0);

    unmount();

    await waitFor(() => {
      expect(queryClient.getMutationCache().getAll()).toHaveLength(0);
    });
  });

  it("asks for a step-up on start, and shows the secret after one more request", async () => {
    const start = answerStart(stepUpRequired, startedWith());
    server.use(http.post(STEP_UP_URL, () => new HttpResponse(null, { status: 204 })));
    const { user } = await renderPanel();

    await user.click(screen.getByRole("button", { name: "Set up a new authenticator" }));
    await screen.findByRole("dialog", { name: "Confirm it is you" });
    expect(screen.queryByText(SECRET)).toBeNull();
    await user.type(screen.getByLabelText("Password"), "not-a-real-password");
    await user.type(screen.getByLabelText("Authenticator code"), "123456");
    await user.click(screen.getByRole("button", { name: "Confirm" }));

    expect(await screen.findByText(SECRET)).toBeVisible();
    expect(start.starts).toBe(2);
  });

  it("asks for a step-up on confirm when the window ended, and confirms with one more request", async () => {
    answerStart();
    const confirm = answerConfirm(stepUpRequired, confirmed);
    server.use(http.post(STEP_UP_URL, () => new HttpResponse(null, { status: 204 })));
    const { user } = await renderPanel();
    await startEnrolment(user);

    await confirmWith(user);
    await screen.findByRole("dialog", { name: "Confirm it is you" });
    // The secret stays on the page behind the dialog.
    expect(screen.getByText(SECRET)).toBeVisible();
    await user.type(screen.getByLabelText("Password"), "not-a-real-password");
    await user.type(screen.getByLabelText("Authenticator code"), "654321");
    await user.click(screen.getByRole("button", { name: "Confirm" }));

    expect(await screen.findByText("Authenticator replaced. Your other devices were signed out.")).toBeVisible();
    expect(confirm.bodies).toHaveLength(2);
  });

  it("says something went wrong when the setup cannot start", async () => {
    answerStart(() => problemResponse(500, "unexpected_error", { title: "Words from the server" }));
    const { user } = await renderPanel();

    await user.click(screen.getByRole("button", { name: "Set up a new authenticator" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong. Try again.");
    expect(document.body.textContent).not.toContain("Words from the server");
  });

  it("explains what the setup does before the owner asks for it", async () => {
    await renderPanel();

    expect(screen.getByRole("heading", { level: 2, name: "Authenticator app" })).toBeVisible();
    expect(screen.getByText(/signed out when you confirm/u)).toBeVisible();
    expect(screen.queryByText(SECRET)).toBeNull();
  });
});
