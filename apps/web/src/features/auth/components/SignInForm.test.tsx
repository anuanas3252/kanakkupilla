import { getSessionQueryKey } from "@kanakku/api-client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { configureApiClient } from "@/shared/api/client";
import { resetAllStores } from "@/shared/stores/reset";
import { useSessionStore } from "@/shared/stores/session";
import { renderInRouter } from "@/test/renderInRouter";
import { setUpMockServer } from "@/test/server";
import { SignInForm } from "./SignInForm";

const server = setUpMockServer();

const SIGN_IN = "/api/v1/auth/sign-in";

const SESSION = {
  absolute_expires_at: "2026-12-11T22:00:00Z",
  csrf_token: "csrf-token-for-test",
  login: "owner",
  session_id: "0198f0a0-0000-7000-8000-000000000001",
  step_up_valid_until: null,
};

const PASSWORD = "not-a-real-password";

const FAILED_COPY = "Sign-in failed. Check your details and try again.";
const GENERIC_COPY = "Something went wrong. Try again.";

interface Sent {
  url: string;
  method: string;
  body: Record<string, unknown>;
}

// Answers sign-in with `respond` and records each request, so a test can read what was sent.
function answerSignIn(respond: () => Response | Promise<Response>): Sent[] {
  const sent: Sent[] = [];
  server.use(
    http.post(SIGN_IN, async ({ request }) => {
      sent.push({ url: request.url, method: request.method, body: (await request.json()) as Record<string, unknown> });
      return respond();
    }),
  );
  return sent;
}

function problem(status: number, code: string, extra: Record<string, unknown> = {}, headers: Record<string, string> = {}) {
  return HttpResponse.json(
    {
      type: `/problems/${code}`,
      title: "Title from the server",
      status,
      code,
      correlation_id: "corr-1",
      ...extra,
    },
    { status, headers: { "Content-Type": "application/problem+json", ...headers } },
  );
}

const signedIn = () => HttpResponse.json(SESSION);
const wrongDetails = () => problem(401, "unauthenticated", { detail: "Sign-in failed." });

async function renderForm(props: { redirect?: string } = {}) {
  const queryClient = new QueryClient();
  const user = userEvent.setup();
  const view = await renderInRouter(
    <QueryClientProvider client={queryClient}>
      <SignInForm {...props} />
    </QueryClientProvider>,
    { routes: ["/", "/sign-in", "/settings/security"], at: "/sign-in" },
  );
  return { ...view, user, queryClient };
}

type User = ReturnType<typeof userEvent.setup>;

async function fillCredentials(user: User, login = "owner", password = PASSWORD) {
  await user.type(screen.getByLabelText("Login"), login);
  await user.type(screen.getByLabelText("Password"), password);
}

async function signInWithCode(user: User, code = "123456") {
  await fillCredentials(user);
  await user.type(screen.getByLabelText("Authenticator code"), code);
  await user.click(screen.getByRole("button", { name: "Sign in" }));
}

const submit = () => screen.getByRole("button", { name: "Sign in" });

// The text of the alert, once it shows. The copy is fixed, so a test compares it whole.
async function alertText() {
  return (await screen.findByRole("alert")).textContent;
}

beforeAll(() => {
  configureApiClient({ getCsrfToken: () => useSessionStore.getState().csrfToken });
});

beforeEach(() => {
  resetAllStores();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("SignInForm", () => {
  it("labels every field and submits with Enter", async () => {
    const sent = answerSignIn(signedIn);
    const { user, router } = await renderForm();

    const login = screen.getByLabelText("Login");
    const password = screen.getByLabelText("Password");
    const code = screen.getByLabelText("Authenticator code");
    expect(login).toHaveAttribute("autocomplete", "username");
    expect(password).toHaveAttribute("type", "password");
    expect(password).toHaveAttribute("autocomplete", "current-password");
    expect(code).toHaveAttribute("autocomplete", "one-time-code");
    expect(code).toHaveAttribute("inputmode", "numeric");

    await user.type(login, "owner");
    await user.type(password, PASSWORD);
    await user.type(code, "123456{Enter}");

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/");
    });
    expect(sent).toHaveLength(1);
    expect(sent[0]?.body).toEqual({ login: "owner", password: PASSWORD, totp_code: "123456" });
  });

  it("switches to recovery code and hides the TOTP field", async () => {
    const sent = answerSignIn(signedIn);
    const { user, router } = await renderForm();
    expect(screen.getByRole("button", { name: "Authenticator code" })).toHaveAttribute("aria-pressed", "true");
    await user.type(screen.getByLabelText("Authenticator code"), "654321");

    await user.click(screen.getByRole("button", { name: "Recovery code" }));

    expect(screen.queryByLabelText("Authenticator code")).toBeNull();
    expect(screen.getByRole("button", { name: "Recovery code" })).toHaveAttribute("aria-pressed", "true");
    const recovery = screen.getByLabelText("Recovery code");
    // A recovery code is not a password: it stays visible, and a browser does not fill it in.
    expect(recovery).not.toHaveAttribute("type", "password");
    expect(recovery).toHaveAttribute("autocomplete", "off");
    await fillCredentials(user);
    await user.type(recovery, "abcd-efgh-ijkl{Enter}");

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/");
    });
    // The code of the other mode is not sent, even though it was typed before.
    expect(sent[0]?.body).toEqual({ login: "owner", password: PASSWORD, recovery_code: "abcd-efgh-ijkl" });
  });

  it("brings the authenticator field back when the owner switches back", async () => {
    const { user } = await renderForm();

    await user.click(screen.getByRole("button", { name: "Recovery code" }));
    await user.click(screen.getByRole("button", { name: "Authenticator code" }));

    expect(screen.getByLabelText("Authenticator code")).toBeVisible();
    expect(screen.queryByLabelText("Recovery code")).toBeNull();
  });

  it('shows "Sign-in failed. Check your details and try again." in an alert on 401, keeps login, clears the code', async () => {
    answerSignIn(wrongDetails);
    const { user } = await renderForm();

    await signInWithCode(user);

    expect(await alertText()).toBe(FAILED_COPY);
    expect(screen.getByLabelText("Login")).toHaveValue("owner");
    expect(screen.getByLabelText("Password")).toHaveValue(PASSWORD);
    const code = screen.getByLabelText("Authenticator code");
    expect(code).toHaveValue("");
    // Focus goes to the first empty field, so the owner can type a fresh code at once.
    expect(code).toHaveFocus();
    expect(submit()).toBeEnabled();
  });

  it("clears the recovery code too on 401, and focuses it", async () => {
    answerSignIn(wrongDetails);
    const { user } = await renderForm();
    await user.type(screen.getByLabelText("Authenticator code"), "123456");
    await user.click(screen.getByRole("button", { name: "Recovery code" }));
    await fillCredentials(user);
    await user.type(screen.getByLabelText("Recovery code"), "abcd-efgh-ijkl");
    await user.click(submit());

    expect(await alertText()).toBe(FAILED_COPY);

    expect(screen.getByLabelText("Recovery code")).toHaveValue("");
    expect(screen.getByLabelText("Recovery code")).toHaveFocus();
    // The authenticator code typed earlier does not come back either.
    await user.click(screen.getByRole("button", { name: "Authenticator code" }));
    expect(screen.getByLabelText("Authenticator code")).toHaveValue("");
  });

  it("never shows text from the server's error body, which is not HTML", async () => {
    answerSignIn(() =>
      problem(401, "unauthenticated", {
        title: "Title <b>from</b> the server",
        detail: "Detail <img src=x onerror=alert(1)> from the server",
      }),
    );
    const { user, container } = await renderForm();

    await signInWithCode(user);

    expect(await alertText()).toBe(FAILED_COPY);
    expect(container.innerHTML).not.toContain("from the server");
    expect(container.querySelector("img, script, b")).toBeNull();
  });

  it("shows the wait time on 429", async () => {
    answerSignIn(() => problem(429, "rate_limited", {}, { "Retry-After": "4" }));
    const { user } = await renderForm();

    await signInWithCode(user);

    expect(await alertText()).toBe("Too many attempts. Try again in 4 seconds.");
    expect(screen.getByLabelText("Login")).toHaveValue("owner");
  });

  it.each([
    ["1", "Too many attempts. Try again in 1 second."],
    ["900", "Too many attempts. Try again in 900 seconds."],
    [undefined, "Too many attempts. Try again later."],
    ["soon", "Too many attempts. Try again later."],
    ["Wed, 21 Oct 2026 07:28:00 GMT", "Too many attempts. Try again later."],
    ["0", "Too many attempts. Try again later."],
    ["3600", "Too many attempts. Try again in 3600 seconds."],
    ["3601", "Too many attempts. Try again later."],
  ])("words the 429 notice for Retry-After %s", async (retryAfter, copy) => {
    answerSignIn(() => problem(429, "rate_limited", {}, retryAfter === undefined ? {} : { "Retry-After": retryAfter }));
    const { user } = await renderForm();

    await signInWithCode(user);

    expect(await alertText()).toBe(copy);
    expect(screen.getByLabelText("Login")).toHaveValue("owner");
  });

  it("shows no wait for a Retry-After of 400 digits, which no timer could hold", async () => {
    answerSignIn(() => problem(429, "rate_limited", {}, { "Retry-After": "9".repeat(400) }));
    const { user } = await renderForm();

    await signInWithCode(user);

    expect(await alertText()).toBe("Too many attempts. Try again later.");
    // With no usable wait the button stays on, so the owner is never locked out by a bad header.
    expect(submit()).toBeEnabled();
  });

  it("keeps the submit button off until the wait of a 429 is over, and then lets the owner try again", async () => {
    answerSignIn(() => problem(429, "rate_limited", {}, { "Retry-After": "1" }));
    const { user } = await renderForm();

    await signInWithCode(user);

    expect(await alertText()).toBe("Too many attempts. Try again in 1 second.");
    expect(submit()).toBeDisabled();
    await waitFor(
      () => {
        expect(submit()).toBeEnabled();
      },
      { timeout: 3000 },
    );
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("does not send a request while the wait of a 429 lasts, even on Enter", async () => {
    const sent = answerSignIn(() => problem(429, "rate_limited", {}, { "Retry-After": "30" }));
    const { user } = await renderForm();
    await signInWithCode(user);
    await screen.findByRole("alert");

    // A fresh, valid code, so that only the wait stops the request.
    await user.clear(screen.getByLabelText("Authenticator code"));
    await user.type(screen.getByLabelText("Authenticator code"), "654321{Enter}");
    // A submit that does not come from the button, such as a script or an extension, is refused too.
    fireEvent.submit(screen.getByRole("form", { name: "Sign in" }));
    await new Promise((resolve) => setTimeout(resolve, 50));

    expect(sent).toHaveLength(1);
  });

  it("maps 422 field errors onto fields", async () => {
    answerSignIn(() =>
      problem(422, "validation_failed", {
        errors: [
          { loc: ["body", "login"], code: "string_too_long", message: "Use at most 128 characters." },
          { loc: ["body", "password"], code: "too_long", message: "Use at most 1,024 characters." },
        ],
      }),
    );
    const { user } = await renderForm();

    await signInWithCode(user);

    const login = await screen.findByLabelText("Login");
    await waitFor(() => {
      expect(login).toHaveAccessibleDescription("Use at most 128 characters.");
    });
    expect(login).toBeInvalid();
    expect(screen.getByLabelText("Password")).toHaveAccessibleDescription("Use at most 1,024 characters.");
    expect(screen.getByLabelText("Password")).toBeInvalid();
    expect(screen.getByLabelText("Authenticator code")).toBeValid();
    // The errors are on the fields, so there is no form-level message, and focus is on the first.
    expect(screen.queryByRole("alert")).toBeNull();
    expect(login).toHaveFocus();
  });

  it.each([
    ["Authenticator code", "totp", "Enter the 6 digits from your authenticator app."],
    ["Recovery code", "recovery", "Enter one recovery code."],
  ])("maps exactly_one_code onto the %s field, by its code", async (label, mode, copy) => {
    answerSignIn(() =>
      problem(422, "validation_failed", {
        errors: [{ loc: ["body"], code: "exactly_one_code", message: "Server text that must not show." }],
      }),
    );
    const { user } = await renderForm();
    if (mode === "recovery") {
      await user.click(screen.getByRole("button", { name: "Recovery code" }));
      await fillCredentials(user);
      await user.type(screen.getByLabelText("Recovery code"), "abcd-efgh-ijkl");
      await user.click(submit());
    } else {
      await signInWithCode(user);
    }

    const field = await screen.findByLabelText(label);
    await waitFor(() => {
      expect(field).toBeInvalid();
    });
    // Fixed copy, never the server's own message.
    expect(field).toHaveAccessibleDescription(copy);
    expect(field).toHaveFocus();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("renders a field message from the server as text", async () => {
    answerSignIn(() =>
      problem(422, "validation_failed", {
        errors: [{ loc: ["body", "login"], code: "value_error", message: "<b>Bold</b> <img src=x onerror=alert(1)>" }],
      }),
    );
    const { user, container } = await renderForm();

    await signInWithCode(user);

    await waitFor(() => {
      expect(screen.getByLabelText("Login")).toBeInvalid();
    });
    expect(screen.getByLabelText("Login")).toHaveAccessibleDescription("<b>Bold</b> <img src=x onerror=alert(1)>");
    expect(container.querySelector("img, b")).toBeNull();
  });

  it("shows the generic message when a 422 names no field of the form", async () => {
    answerSignIn(() =>
      problem(422, "validation_failed", { errors: [{ loc: ["body", "nickname"], code: "extra_forbidden", message: "x" }] }),
    );
    const { user } = await renderForm();

    await signInWithCode(user);

    expect(await alertText()).toBe(GENERIC_COPY);
  });

  it.each([
    ["a 500 problem", () => problem(500, "unexpected", { detail: "secret-detail", title: "Boom <b>x</b>" })],
    ["a 503 in maintenance", () => problem(503, "unavailable", { detail: "secret-detail" }, { "Retry-After": "60" })],
    ["a 403 from the Origin check", () => problem(403, "origin_mismatch", { detail: "secret-detail" })],
    ["an HTML error page", () => new HttpResponse("<h1>Bad gateway secret-detail</h1>", { status: 502, headers: { "Content-Type": "text/html" } })],
    ["a lost connection", () => HttpResponse.error()],
  ])("shows fixed generic copy for %s", async (_name, respond) => {
    answerSignIn(respond);
    const { user, container } = await renderForm();

    await signInWithCode(user);

    expect(await alertText()).toBe(GENERIC_COPY);
    expect(container.innerHTML).not.toContain("secret-detail");
    expect(container.querySelector("b, h1")).toBeNull();
    expect(screen.getByLabelText("Login")).toHaveValue("owner");
  });

  it("stores the csrf token in memory and navigates to the safe redirect on success", async () => {
    const setItem = vi.spyOn(Storage.prototype, "setItem");
    answerSignIn(signedIn);
    const { user, router, queryClient } = await renderForm({ redirect: "/settings/security" });

    await signInWithCode(user);

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/settings/security");
    });
    expect(useSessionStore.getState().csrfToken).toBe("csrf-token-for-test");
    // The session query holds the session the API just returned, so the next page need not ask. It
    // sits under the key the generated client builds for getSession.
    expect(queryClient.getQueryData(getSessionQueryKey())).toEqual(SESSION);
    expect(queryClient.getQueryCache().getAll()).toHaveLength(1);
    // Web Storage is local and session storage alike: both are written through Storage.setItem.
    expect(setItem).not.toHaveBeenCalled();
    expect(document.cookie).toBe("");
  });

  it.each([
    ["no redirect", undefined],
    ["a redirect to another site", "//evil.com"],
    ["an absolute URL", "https://evil.com/phish"],
    ["a backslash", "/\\evil.com"],
    ["a tab that hides a second slash", "/\t/evil.com"],
    ["a line break that hides a second slash", "/\n/evil.com"],
    ["an empty redirect", ""],
  ])("goes to the start page for %s", async (_name, redirect) => {
    answerSignIn(signedIn);
    const { user, router } = await renderForm({ redirect });

    await signInWithCode(user);

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/");
    });
    expect(router.state.location.href).toBe("/");
  });

  it("keeps the query and the hash of the page the owner came from", async () => {
    answerSignIn(signedIn);
    const { user, router } = await renderForm({ redirect: "/settings/security?tab=sessions#revoke" });

    await signInWithCode(user);

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/settings/security");
    });
    expect(router.state.location.href).toBe("/settings/security?tab=sessions#revoke");
  });

  it("replaces the sign-in page in the history, so Back does not return to it", async () => {
    answerSignIn(signedIn);
    const { user, router } = await renderForm({ redirect: "/settings/security" });

    await signInWithCode(user);
    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/settings/security");
    });

    // A push would leave two entries, the sign-in page and the page after it.
    expect(router.history.length).toBe(1);
  });

  // The request body holds the login, the password and the code. The mutation cache keeps the
  // variables of a mutation until it is dropped, so the form must drop it as soon as it is done.
  function heldVariables(queryClient: Awaited<ReturnType<typeof renderForm>>["queryClient"]) {
    return queryClient
      .getMutationCache()
      .getAll()
      .filter((mutation) => mutation.state.variables !== undefined);
  }

  it("keeps no credentials in the mutation cache after a successful sign-in", async () => {
    answerSignIn(signedIn);
    const { user, router, queryClient } = await renderForm();

    await signInWithCode(user);
    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/");
    });

    await waitFor(() => {
      expect(heldVariables(queryClient)).toHaveLength(0);
    });
    expect(queryClient.getMutationCache().getAll()).toHaveLength(0);
  });

  it.each([
    ["wrong details (401)", wrongDetails],
    ["a throttled attempt (429)", () => problem(429, "rate_limited", {}, { "Retry-After": "30" })],
    ["a server error (500)", () => problem(500, "unexpected")],
    ["a lost connection", () => HttpResponse.error()],
  ])("keeps no credentials in the mutation cache after a failed sign-in: %s", async (_name, respond) => {
    answerSignIn(respond);
    const { user, queryClient } = await renderForm();

    await signInWithCode(user);
    await screen.findByRole("alert");

    await waitFor(() => {
      expect(heldVariables(queryClient)).toHaveLength(0);
    });
    expect(queryClient.getMutationCache().getAll()).toHaveLength(0);
  });

  it("sends the credentials only in the body of a POST, never in the URL, and the page URL stays clean", async () => {
    const sent = answerSignIn(signedIn);
    const { user, router } = await renderForm();

    await signInWithCode(user, "123456");
    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/");
    });

    expect(sent[0]?.method).toBe("POST");
    const url = new URL(sent[0]?.url ?? "");
    expect(url.search).toBe("");
    expect(url.href).not.toContain(PASSWORD);
    for (const location of [router.state.location.href, globalThis.location.href]) {
      expect(location).not.toContain(PASSWORD);
      expect(location).not.toContain("123456");
      expect(location).not.toContain("owner");
    }
  });

  it("is a POST form that the browser cannot submit into the URL, and turns off native validation", async () => {
    await renderForm();

    const form = screen.getByRole("form", { name: "Sign in" });

    expect(form).toHaveAttribute("method", "post");
    expect(form).toHaveAttribute("novalidate");
  });

  it("sends the password exactly as typed", async () => {
    const sent = answerSignIn(signedIn);
    const { user, router } = await renderForm();
    const password = " Pa ss!w0rdé ";

    await user.type(screen.getByLabelText("Login"), "owner");
    await user.type(screen.getByLabelText("Password"), password);
    await user.type(screen.getByLabelText("Authenticator code"), "123456{Enter}");

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/");
    });
    expect(sent[0]?.body.password).toBe(password);
  });

  it("sends an authenticator code pasted with a space as 6 digits", async () => {
    const sent = answerSignIn(signedIn);
    const { user, router } = await renderForm();

    await signInWithCode(user, "123 456");

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/");
    });
    expect(sent[0]?.body.totp_code).toBe("123456");
  });

  it("sends one request while one is pending, and disables the button meanwhile", async () => {
    let release: () => void = () => undefined;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    const sent = answerSignIn(async () => {
      await gate;
      return signedIn();
    });
    const { user, router } = await renderForm();
    await fillCredentials(user);
    await user.type(screen.getByLabelText("Authenticator code"), "123456");

    await user.click(submit());
    await waitFor(() => {
      expect(submit()).toBeDisabled();
    });
    await user.type(screen.getByLabelText("Authenticator code"), "{Enter}");
    fireEvent.submit(screen.getByRole("form", { name: "Sign in" }));
    release();

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/");
    });
    expect(sent).toHaveLength(1);
  });

  it("shows field errors and sends nothing when the form is empty, and focuses the first field", async () => {
    const sent = answerSignIn(signedIn);
    const { user } = await renderForm();

    await user.click(submit());

    const login = await screen.findByLabelText("Login");
    await waitFor(() => {
      expect(login).toBeInvalid();
    });
    expect(screen.getByLabelText("Password")).toBeInvalid();
    expect(screen.getByLabelText("Authenticator code")).toBeInvalid();
    expect(login).toHaveFocus();
    expect(sent).toHaveLength(0);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("keeps what the owner typed when a field is wrong", async () => {
    const sent = answerSignIn(signedIn);
    const { user } = await renderForm();
    await fillCredentials(user);
    await user.type(screen.getByLabelText("Authenticator code"), "12345");

    await user.click(submit());

    await waitFor(() => {
      expect(screen.getByLabelText("Authenticator code")).toBeInvalid();
    });
    expect(screen.getByLabelText("Login")).toHaveValue("owner");
    expect(screen.getByLabelText("Password")).toHaveValue(PASSWORD);
    expect(screen.getByLabelText("Authenticator code")).toHaveFocus();
    expect(sent).toHaveLength(0);
  });

  it("clears an alert when the owner submits again", async () => {
    let attempts = 0;
    answerSignIn(() => {
      attempts += 1;
      return attempts === 1 ? wrongDetails() : signedIn();
    });
    const { user, router } = await renderForm();
    await signInWithCode(user);
    await screen.findByRole("alert");

    await user.type(screen.getByLabelText("Authenticator code"), "654321{Enter}");

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/");
    });
    expect(attempts).toBe(2);
  });

  it("has an accessible group for the mode switch", async () => {
    await renderForm();

    const group = screen.getByRole("group", { name: "Second factor" });

    expect(within(group).getAllByRole("button")).toHaveLength(2);
  });
});
