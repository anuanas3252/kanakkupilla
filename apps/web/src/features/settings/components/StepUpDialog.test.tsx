import { getSessionQueryKey } from "@kanakku/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { configureApiClient } from "@/shared/api/client";
import { ApiProblem } from "@/shared/api/problem";
import { resetAllStores } from "@/shared/stores/reset";
import { useSessionStore } from "@/shared/stores/session";
import { Button } from "@/shared/ui";
import { problemResponse, unauthenticated } from "@/test/problemResponse";
import { renderFeature } from "@/test/renderFeature";
import { setUpMockServer } from "@/test/server";
import { StepUpProvider, useStepUp } from "../useStepUp";
import { StepUpDialog } from "./StepUpDialog";

const server = setUpMockServer();

const STEP_UP = "/api/v1/auth/step-up";
const PASSWORD = "not-a-real-password";

// Answers step-up with `respond` and records each body and URL.
function answerStepUp(respond: () => Response = () => new HttpResponse(null, { status: 204 })) {
  const sent: { url: string; body: unknown }[] = [];
  server.use(
    http.post(STEP_UP, async ({ request }) => {
      sent.push({ url: request.url, body: await request.json() });
      return respond();
    }),
  );
  return sent;
}

type User = Awaited<ReturnType<typeof renderFeature>>["user"];

async function fillAndConfirm(user: User, { password = PASSWORD, code = "123456" } = {}) {
  await user.type(screen.getByLabelText("Password"), password);
  await user.type(screen.getByLabelText("Authenticator code"), code);
  await user.click(screen.getByRole("button", { name: "Confirm" }));
}

beforeAll(() => {
  configureApiClient({ getCsrfToken: () => useSessionStore.getState().csrfToken });
});

afterEach(() => {
  vi.restoreAllMocks();
  resetAllStores();
});

// The dialog as a page uses it: an action that needs a step-up, run through useStepUp.
function Probe({ action, onSettled }: { action: () => Promise<string>; onSettled: (result: string) => void }) {
  const stepUp = useStepUp();
  return (
    <Button
      onClick={() => {
        stepUp.run(action).then(
          (value) => {
            onSettled(`done: ${value}`);
          },
          (error: unknown) => {
            onSettled(`failed: ${error instanceof ApiProblem ? error.code : "other"}`);
          },
        );
      }}
    >
      Change something
    </Button>
  );
}

function needsStepUpOnce() {
  return vi
    .fn<() => Promise<string>>()
    .mockRejectedValueOnce(new ApiProblem({ status: 401, code: "step_up_required", title: "Step-up required" }))
    .mockResolvedValueOnce("changed");
}

describe("StepUpDialog", () => {
  it("appears on step_up_required and retries the action once", async () => {
    const sent = answerStepUp();
    const action = needsStepUpOnce();
    const onSettled = vi.fn();
    const { user } = await renderFeature(
      <StepUpProvider>
        <Probe action={action} onSettled={onSettled} />
      </StepUpProvider>,
    );

    await user.click(screen.getByRole("button", { name: "Change something" }));

    const dialog = await screen.findByRole("dialog", { name: "Confirm it is you" });
    expect(action).toHaveBeenCalledTimes(1);

    await fillAndConfirm(user);

    await waitFor(() => {
      expect(onSettled).toHaveBeenCalledWith("done: changed");
    });
    expect(action).toHaveBeenCalledTimes(2);
    expect(sent).toHaveLength(1);
    expect(sent[0]?.body).toEqual({ password: PASSWORD, totp_code: "123456" });
    expect(dialog).not.toBeInTheDocument();
  });
});

describe("StepUpDialog as a component", () => {
  it("renders nothing while it is closed", async () => {
    await renderFeature(<StepUpDialog open={false} onSuccess={vi.fn()} onCancel={vi.fn()} />);

    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("tells the owner to use a new code, not the one that signed them in", async () => {
    await renderFeature(<StepUpDialog open onSuccess={vi.fn()} onCancel={vi.fn()} />);

    const dialog = await screen.findByRole("dialog", { name: "Confirm it is you" });
    expect(dialog).toHaveAccessibleDescription(/new code from your authenticator app/u);
    expect(dialog).toHaveAccessibleDescription(/Do not use the code you signed in with\. Wait for the next one\./u);
  });

  it("asks for the password and the code with the right input hints, and focuses the first field", async () => {
    await renderFeature(<StepUpDialog open onSuccess={vi.fn()} onCancel={vi.fn()} />);

    const password = await screen.findByLabelText("Password");
    const code = screen.getByLabelText("Authenticator code");
    expect(password).toHaveAttribute("type", "password");
    expect(password).toHaveAttribute("autocomplete", "current-password");
    expect(code).toHaveAttribute("autocomplete", "one-time-code");
    expect(code).toHaveAttribute("inputmode", "numeric");
    expect(password).toHaveFocus();
  });

  it("keeps focus inside the dialog while the owner tabs through it", async () => {
    const { user } = await renderFeature(<StepUpDialog open onSuccess={vi.fn()} onCancel={vi.fn()} />);
    const dialog = await screen.findByRole("dialog");

    for (let step = 0; step < 12; step += 1) {
      await user.tab();
      expect(dialog).toContainElement(document.activeElement as HTMLElement);
    }
  });

  it("sends nothing and says what is wrong when a field is empty or the code is not six digits", async () => {
    const sent = answerStepUp();
    const { user } = await renderFeature(<StepUpDialog open onSuccess={vi.fn()} onCancel={vi.fn()} />);
    await screen.findByRole("dialog");

    await user.click(screen.getByRole("button", { name: "Confirm" }));
    expect(await screen.findByText("Enter your password.")).toBeVisible();
    expect(screen.getByText("Enter the 6 digits from your authenticator app.")).toBeVisible();

    await user.type(screen.getByLabelText("Password"), PASSWORD);
    await user.type(screen.getByLabelText("Authenticator code"), "12345");
    await user.click(screen.getByRole("button", { name: "Confirm" }));

    expect(await screen.findByText("Enter the 6 digits from your authenticator app.")).toBeVisible();
    expect(sent).toHaveLength(0);
  });

  it("sends the password only in the body, never in the URL, and keeps it out of browser storage", async () => {
    const setItem = vi.spyOn(Storage.prototype, "setItem");
    const sent = answerStepUp();
    const onSuccess = vi.fn();
    const { user } = await renderFeature(<StepUpDialog open onSuccess={onSuccess} onCancel={vi.fn()} />);
    await screen.findByRole("dialog");

    // A code with a space, as an authenticator app shows it.
    await fillAndConfirm(user, { password: " pass word ", code: "123 456" });

    await waitFor(() => {
      expect(onSuccess).toHaveBeenCalledTimes(1);
    });
    expect(sent[0]?.url).not.toContain("pass");
    expect(new URL(sent[0]?.url ?? "").search).toBe("");
    // The password goes exactly as typed, and the code without its space.
    expect(sent[0]?.body).toEqual({ password: " pass word ", totp_code: "123456" });
    expect(setItem).not.toHaveBeenCalled();
    expect(document.cookie).toBe("");
  });

  it("sends one step-up when the form is submitted twice before the first request has started", async () => {
    let release: () => void = () => undefined;
    const held = new Promise<void>((resolve) => {
      release = resolve;
    });
    const sent: unknown[] = [];
    server.use(
      http.post(STEP_UP, async ({ request }) => {
        sent.push(await request.json());
        await held;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const onSuccess = vi.fn();
    const { user } = await renderFeature(<StepUpDialog open onSuccess={onSuccess} onCancel={vi.fn()} />);
    await screen.findByRole("dialog");
    await user.type(screen.getByLabelText("Password"), PASSWORD);
    await user.type(screen.getByLabelText("Authenticator code"), "123456");
    const form = screen.getByLabelText("Password").closest("form");

    fireEvent.submit(form as HTMLFormElement);
    fireEvent.submit(form as HTMLFormElement);
    release();

    await waitFor(() => {
      expect(onSuccess).toHaveBeenCalledTimes(1);
    });
    expect(sent).toHaveLength(1);
  });

  it("marks the session query stale after a step-up, because the step-up window changed", async () => {
    answerStepUp();
    const { user, queryClient } = await renderFeature(<StepUpDialog open onSuccess={vi.fn()} onCancel={vi.fn()} />);
    queryClient.setQueryData(getSessionQueryKey(), { step_up_valid_until: null });
    await screen.findByRole("dialog");

    await fillAndConfirm(user);

    await waitFor(() => {
      expect(queryClient.getQueryState(getSessionQueryKey())?.isInvalidated).toBe(true);
    });
  });

  it("stays open and shows one fixed message when the password or the code is wrong", async () => {
    const sent = answerStepUp(unauthenticated);
    const onSuccess = vi.fn();
    const { user } = await renderFeature(<StepUpDialog open onSuccess={onSuccess} onCancel={vi.fn()} />);
    await screen.findByRole("dialog");

    await fillAndConfirm(user);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("That did not work. Check your password and use a new code, then try again.");
    expect(screen.getByRole("dialog")).toBeVisible();
    expect(onSuccess).not.toHaveBeenCalled();
    expect(sent).toHaveLength(1);
    // The used code is no use again, so the field is empty and has focus. The password stays.
    expect(screen.getByLabelText("Authenticator code")).toHaveValue("");
    expect(screen.getByLabelText("Authenticator code")).toHaveFocus();
    expect(screen.getByLabelText("Password")).toHaveValue(PASSWORD);
  });

  it("never shows the server's own words", async () => {
    answerStepUp(() => problemResponse(401, "unauthenticated", { title: "Words from the server", detail: "More words" }));
    const { user } = await renderFeature(<StepUpDialog open onSuccess={vi.fn()} onCancel={vi.fn()} />);
    await screen.findByRole("dialog");

    await fillAndConfirm(user);

    await screen.findByRole("alert");
    expect(document.body.textContent).not.toContain("Words from the server");
    expect(document.body.textContent).not.toContain("More words");
  });

  it("shows the wait when the API throttles the step-up", async () => {
    answerStepUp(() => problemResponse(429, "rate_limited", {}, { "Retry-After": "30" }));
    const { user } = await renderFeature(<StepUpDialog open onSuccess={vi.fn()} onCancel={vi.fn()} />);
    await screen.findByRole("dialog");

    await fillAndConfirm(user);

    expect(await screen.findByRole("alert")).toHaveTextContent("Too many attempts. Try again in 30 seconds.");
    expect(screen.getByRole("dialog")).toBeVisible();
  });

  it("says something went wrong for any other failure", async () => {
    answerStepUp(() => problemResponse(503, "unavailable", {}, { "Retry-After": "60" }));
    const { user } = await renderFeature(<StepUpDialog open onSuccess={vi.fn()} onCancel={vi.fn()} />);
    await screen.findByRole("dialog");

    await fillAndConfirm(user);

    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong. Try again.");
  });

  it("cancels with the Cancel button and with Escape", async () => {
    const sent = answerStepUp();
    const onCancel = vi.fn();
    const { user } = await renderFeature(<StepUpDialog open onSuccess={vi.fn()} onCancel={onCancel} />);
    const dialog = await screen.findByRole("dialog");

    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(onCancel).toHaveBeenCalledTimes(1);

    await user.keyboard("{Escape}");
    expect(onCancel).toHaveBeenCalledTimes(2);
    expect(sent).toHaveLength(0);
  });
});
