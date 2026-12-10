import { listSessionsQueryKey } from "@kanakku/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { configureApiClient } from "@/shared/api/client";
import { resetAllStores } from "@/shared/stores/reset";
import { useSessionStore } from "@/shared/stores/session";
import { problemResponse, stepUpRequired } from "@/test/problemResponse";
import { renderFeature } from "@/test/renderFeature";
import { setUpMockServer } from "@/test/server";
import { StepUpProvider } from "../useStepUp";
import { ChangePasswordForm } from "./ChangePasswordForm";

const server = setUpMockServer();

const PASSWORD_URL = "/api/v1/auth/password";
const STEP_UP_URL = "/api/v1/auth/step-up";

const NEW_PASSWORD = "a-new-test-password";

type Features = Awaited<ReturnType<typeof renderFeature>>;

function renderForm() {
  return renderFeature(
    <StepUpProvider>
      <ChangePasswordForm />
    </StepUpProvider>,
  );
}

// Answers the password change with each of `responses` in turn, and records each body.
function answerChange(...responses: (() => Response)[]) {
  const sent: { url: string; body: unknown; csrf: string | null }[] = [];
  let index = 0;
  server.use(
    http.post(PASSWORD_URL, async ({ request }) => {
      sent.push({ url: request.url, body: await request.json(), csrf: request.headers.get("X-CSRF-Token") });
      const respond = responses[Math.min(index, responses.length - 1)] ?? (() => new HttpResponse(null, { status: 204 }));
      index += 1;
      return respond();
    }),
  );
  return sent;
}

const changed = () => new HttpResponse(null, { status: 204 });

async function typePasswords(user: Features["user"], password = NEW_PASSWORD, again = password) {
  await user.type(screen.getByLabelText("New password"), password);
  await user.type(screen.getByLabelText("Confirm new password"), again);
}

const submit = () => screen.getByRole("button", { name: "Change password" });

beforeAll(() => {
  configureApiClient({ getCsrfToken: () => useSessionStore.getState().csrfToken });
});

afterEach(() => {
  vi.restoreAllMocks();
  resetAllStores();
});

describe("ChangePasswordForm", () => {
  it("shows the 422 field error under new password", async () => {
    answerChange(() =>
      problemResponse(422, "validation_failed", {
        errors: [{ loc: ["body", "new_password"], code: "too_short", message: "Use at least 12 characters." }],
      }),
    );
    const { user } = await renderForm();

    await typePasswords(user);
    await user.click(submit());

    const field = screen.getByLabelText("New password");
    const message = await screen.findByText("Use at least 12 characters.");
    expect(message).toBeVisible();
    expect(field).toHaveAttribute("aria-invalid", "true");
    expect(field.getAttribute("aria-describedby")).toContain(message.id);
    expect(screen.getByLabelText("Confirm new password")).not.toHaveAttribute("aria-invalid", "true");
    // The form keeps what the owner typed, so they can fix it.
    expect(field).toHaveValue(NEW_PASSWORD);
  });

  it("labels its fields as new passwords, and shows the card heading", async () => {
    await renderForm();

    expect(screen.getByRole("heading", { level: 2, name: "Password" })).toBeVisible();
    for (const label of ["New password", "Confirm new password"]) {
      const field = screen.getByLabelText(label);
      expect(field).toHaveAttribute("type", "password");
      expect(field).toHaveAttribute("autocomplete", "new-password");
    }
    expect(screen.getByText("Use 12 to 1,024 characters.")).toBeVisible();
  });

  it("changes the password, says that other devices were signed out, resets the form and refreshes the sessions", async () => {
    useSessionStore.getState().setCsrfToken("csrf-token-for-test");
    // A password with spaces at both ends goes exactly as typed.
    const typed = "  spaced out password  ";
    const sent = answerChange(changed);
    const { user, queryClient } = await renderForm();
    queryClient.setQueryData(listSessionsQueryKey(), { items: [] });

    await typePasswords(user, typed);
    await user.click(submit());

    expect(await screen.findByText("Password changed. Your other devices were signed out.")).toBeVisible();
    expect(sent).toHaveLength(1);
    expect(sent[0]?.body).toEqual({ new_password: typed });
    expect(sent[0]?.csrf).toBe("csrf-token-for-test");
    expect(screen.getByLabelText("New password")).toHaveValue("");
    expect(screen.getByLabelText("Confirm new password")).toHaveValue("");
    expect(queryClient.getQueryState(listSessionsQueryKey())?.isInvalidated).toBe(true);
    // The password is not kept by the mutation cache once the request is done.
    await waitFor(() => {
      expect(queryClient.getMutationCache().getAll()).toHaveLength(0);
    });
  });

  it("asks for a step-up when the API requires it, then changes the password with one more request", async () => {
    const sent = answerChange(stepUpRequired, changed);
    let steps = 0;
    server.use(
      http.post(STEP_UP_URL, () => {
        steps += 1;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const { user } = await renderForm();

    await typePasswords(user);
    await user.click(submit());
    const dialog = await screen.findByRole("dialog", { name: "Confirm it is you" });
    await user.type(within(dialog).getByLabelText("Password"), "not-a-real-password");
    await user.type(within(dialog).getByLabelText("Authenticator code"), "123456");
    await user.click(within(dialog).getByRole("button", { name: "Confirm" }));

    expect(await screen.findByText("Password changed. Your other devices were signed out.")).toBeVisible();
    expect(sent).toHaveLength(2);
    expect(steps).toBe(1);
    expect(sent[1]?.body).toEqual({ new_password: NEW_PASSWORD });
  });

  it("keeps what was typed and shows no error when the owner cancels the step-up", async () => {
    const sent = answerChange(stepUpRequired);
    const { user } = await renderForm();

    await typePasswords(user);
    await user.click(submit());
    await screen.findByRole("dialog");
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    expect(sent).toHaveLength(1);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByLabelText("New password")).toHaveValue(NEW_PASSWORD);
    expect(submit()).toBeEnabled();
    expect(submit()).toHaveFocus();
  });

  it("sends nothing and says what is wrong when the passwords differ", async () => {
    const sent = answerChange(changed);
    const { user } = await renderForm();

    await typePasswords(user, NEW_PASSWORD, "another-test-password");
    await user.click(submit());

    const message = await screen.findByText("The passwords do not match.");
    expect(screen.getByLabelText("Confirm new password")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText("Confirm new password").getAttribute("aria-describedby")).toContain(message.id);
    expect(sent).toHaveLength(0);
  });

  it("sends nothing for a password shorter than 12 characters or longer than 1,024", async () => {
    const sent = answerChange(changed);
    const { user } = await renderForm();

    await typePasswords(user, "short-pass1");
    await user.click(submit());
    expect(await screen.findByText("Use at least 12 characters.")).toBeVisible();

    await user.clear(screen.getByLabelText("New password"));
    await user.clear(screen.getByLabelText("Confirm new password"));
    const tooLong = "x".repeat(1025);
    await user.click(screen.getByLabelText("New password"));
    await user.paste(tooLong);
    await user.click(screen.getByLabelText("Confirm new password"));
    await user.paste(tooLong);
    await user.click(submit());

    expect(await screen.findByText("Use at most 1,024 characters.")).toBeVisible();
    expect(sent).toHaveLength(0);
  });

  it("never trims: twelve spaces are twelve characters", async () => {
    const sent = answerChange(changed);
    const { user } = await renderForm();

    await typePasswords(user, " ".repeat(12));
    await user.click(submit());

    await waitFor(() => {
      expect(sent).toHaveLength(1);
    });
    expect(sent[0]?.body).toEqual({ new_password: " ".repeat(12) });
  });

  it("counts characters the way the API does, after NFKC: six ligatures are twelve letters", async () => {
    const sent = answerChange(changed);
    const { user } = await renderForm();
    // "\uFB01" is the "fi" ligature. NFKC turns it into two letters.
    const ligatures = "\uFB01".repeat(6);

    await typePasswords(user, ligatures);
    await user.click(submit());

    await waitFor(() => {
      expect(sent).toHaveLength(1);
    });
    // The password goes as typed. The API normalises it, and the form never alters it.
    expect(sent[0]?.body).toEqual({ new_password: ligatures });
  });

  it("says something went wrong for any other failure, and keeps the form", async () => {
    answerChange(() => problemResponse(500, "unexpected_error", { title: "Words from the server" }));
    const { user } = await renderForm();

    await typePasswords(user);
    await user.click(submit());

    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong. Try again.");
    expect(document.body.textContent).not.toContain("Words from the server");
    expect(screen.getByLabelText("New password")).toHaveValue(NEW_PASSWORD);
  });

  it("shows the wait when the API throttles the change", async () => {
    answerChange(() => problemResponse(429, "rate_limited", {}, { "Retry-After": "20" }));
    const { user } = await renderForm();

    await typePasswords(user);
    await user.click(submit());

    expect(await screen.findByRole("alert")).toHaveTextContent("Too many attempts. Try again in 20 seconds.");
  });

  it("shows a 422 that names no field of the form as a general failure", async () => {
    answerChange(() => problemResponse(422, "validation_failed", { errors: [{ loc: ["body"], code: "x", message: "m" }] }));
    const { user } = await renderForm();

    await typePasswords(user);
    await user.click(submit());

    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong. Try again.");
  });

  it("sends one request when the button is pressed twice, and never stores the password", async () => {
    const setItem = vi.spyOn(Storage.prototype, "setItem");
    let release: () => void = () => undefined;
    const held = new Promise<void>((resolve) => {
      release = resolve;
    });
    const sent: unknown[] = [];
    server.use(
      http.post(PASSWORD_URL, async ({ request }) => {
        sent.push(await request.json());
        await held;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const { user } = await renderForm();

    await typePasswords(user);
    await user.dblClick(submit());
    release();

    expect(await screen.findByText("Password changed. Your other devices were signed out.")).toBeVisible();
    expect(sent).toHaveLength(1);
    expect(setItem).not.toHaveBeenCalled();
    expect(document.cookie).toBe("");
  });

  it("sends one request when the form is submitted twice before the first request has started", async () => {
    let release: () => void = () => undefined;
    const held = new Promise<void>((resolve) => {
      release = resolve;
    });
    const sent: unknown[] = [];
    server.use(
      http.post(PASSWORD_URL, async ({ request }) => {
        sent.push(await request.json());
        await held;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const { user } = await renderForm();
    await typePasswords(user);
    const form = screen.getByLabelText("New password").closest("form");

    // Two Enter presses, one after the other, before the form has finished checking the first.
    fireEvent.submit(form as HTMLFormElement);
    fireEvent.submit(form as HTMLFormElement);
    release();

    expect(await screen.findByText("Password changed. Your other devices were signed out.")).toBeVisible();
    expect(sent).toHaveLength(1);
  });
});
