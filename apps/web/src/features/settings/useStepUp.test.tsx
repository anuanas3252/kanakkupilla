import { render, screen, waitFor } from "@testing-library/react";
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
import { StepUpProvider, useStepUp } from "./useStepUp";

const server = setUpMockServer();

const STEP_UP = "/api/v1/auth/step-up";
const PASSWORD = "not-a-real-password";

function stepUpRequired(): ApiProblem {
  return new ApiProblem({ status: 401, code: "step_up_required", title: "Step-up required" });
}

type Settled = { status: "done"; value: string } | { status: "failed"; error: unknown };

// Two buttons, each running one action through the hook, and a record of how each run ended.
function Probe({ actions, settled }: { actions: (() => Promise<string>)[]; settled: Settled[] }) {
  const stepUp = useStepUp();
  return (
    <>
      {actions.map((action, index) => (
        <Button
          key={String(index)}
          onClick={() => {
            stepUp.run(action).then(
              (value) => settled.push({ status: "done", value }),
              (error: unknown) => settled.push({ status: "failed", error }),
            );
          }}
        >
          {`Run ${String(index + 1)}`}
        </Button>
      ))}
    </>
  );
}

function answerStepUp(respond: () => Response = () => new HttpResponse(null, { status: 204 })) {
  const sent: unknown[] = [];
  server.use(
    http.post(STEP_UP, async ({ request }) => {
      sent.push(await request.json());
      return respond();
    }),
  );
  return sent;
}

async function renderProbe(actions: (() => Promise<string>)[]) {
  const settled: Settled[] = [];
  const view = await renderFeature(
    <StepUpProvider>
      <Probe actions={actions} settled={settled} />
    </StepUpProvider>,
  );
  return { ...view, settled };
}

async function confirmStepUp(user: Awaited<ReturnType<typeof renderFeature>>["user"]) {
  await screen.findByRole("dialog", { name: "Confirm it is you" });
  await user.type(screen.getByLabelText("Password"), PASSWORD);
  await user.type(screen.getByLabelText("Authenticator code"), "123456");
  await user.click(screen.getByRole("button", { name: "Confirm" }));
}

beforeAll(() => {
  configureApiClient({ getCsrfToken: () => useSessionStore.getState().csrfToken });
});

afterEach(() => {
  resetAllStores();
});

describe("useStepUp", () => {
  it("returns the result of an action that needs no step-up, and opens no dialog", async () => {
    const sent = answerStepUp();
    const action = vi.fn(() => Promise.resolve("changed"));
    const { user, settled } = await renderProbe([action]);

    await user.click(screen.getByRole("button", { name: "Run 1" }));

    await waitFor(() => {
      expect(settled).toEqual([{ status: "done", value: "changed" }]);
    });
    expect(action).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(sent).toHaveLength(0);
  });

  it.each([
    ["another problem", new ApiProblem({ status: 401, code: "unauthenticated", title: "Sign in." })],
    ["a validation problem", new ApiProblem({ status: 422, code: "validation_failed", title: "Invalid" })],
    ["a network error", new TypeError("Failed to fetch")],
  ])("passes %s on, and opens no dialog", async (_name, error) => {
    const action = vi.fn(() => Promise.reject(error));
    const { user, settled } = await renderProbe([action]);

    await user.click(screen.getByRole("button", { name: "Run 1" }));

    await waitFor(() => {
      expect(settled).toHaveLength(1);
    });
    expect(settled[0]).toEqual({ status: "failed", error });
    expect(action).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("opens the dialog on step_up_required, proves the step-up, and runs the action once more", async () => {
    const sent = answerStepUp();
    const action = vi
      .fn<() => Promise<string>>()
      .mockRejectedValueOnce(stepUpRequired())
      .mockResolvedValueOnce("changed");
    const { user, settled } = await renderProbe([action]);

    await user.click(screen.getByRole("button", { name: "Run 1" }));
    await confirmStepUp(user);

    await waitFor(() => {
      expect(settled).toEqual([{ status: "done", value: "changed" }]);
    });
    expect(action).toHaveBeenCalledTimes(2);
    expect(sent).toHaveLength(1);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("runs the action exactly once more, even if it asks for a step-up again", async () => {
    answerStepUp();
    const again = stepUpRequired();
    const action = vi.fn<() => Promise<string>>().mockRejectedValueOnce(stepUpRequired()).mockRejectedValue(again);
    const { user, settled } = await renderProbe([action]);

    await user.click(screen.getByRole("button", { name: "Run 1" }));
    await confirmStepUp(user);

    await waitFor(() => {
      expect(settled).toHaveLength(1);
    });
    expect(settled[0]).toEqual({ status: "failed", error: again });
    expect(action).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("passes on a failure of the retry, and it does not retry again", async () => {
    answerStepUp();
    const failure = new ApiProblem({ status: 422, code: "validation_failed", title: "Invalid" });
    const action = vi.fn<() => Promise<string>>().mockRejectedValueOnce(stepUpRequired()).mockRejectedValue(failure);
    const { user, settled } = await renderProbe([action]);

    await user.click(screen.getByRole("button", { name: "Run 1" }));
    await confirmStepUp(user);

    await waitFor(() => {
      expect(settled).toEqual([{ status: "failed", error: failure }]);
    });
    expect(action).toHaveBeenCalledTimes(2);
  });

  it("does not run the action again while the step-up fails, and runs it once after it works", async () => {
    let attempt = 0;
    const sent = answerStepUp(() => {
      attempt += 1;
      return attempt === 1 ? unauthenticated() : new HttpResponse(null, { status: 204 });
    });
    const action = vi
      .fn<() => Promise<string>>()
      .mockRejectedValueOnce(stepUpRequired())
      .mockResolvedValueOnce("changed");
    const { user, settled } = await renderProbe([action]);

    await user.click(screen.getByRole("button", { name: "Run 1" }));
    await confirmStepUp(user);

    expect(await screen.findByRole("alert")).toHaveTextContent("That did not work.");
    expect(screen.getByRole("dialog")).toBeVisible();
    expect(action).toHaveBeenCalledTimes(1);
    expect(settled).toHaveLength(0);

    await user.type(screen.getByLabelText("Authenticator code"), "654321");
    await user.click(screen.getByRole("button", { name: "Confirm" }));

    await waitFor(() => {
      expect(settled).toEqual([{ status: "done", value: "changed" }]);
    });
    expect(action).toHaveBeenCalledTimes(2);
    expect(sent).toHaveLength(2);
  });

  it("rejects with the original step_up_required problem when the owner cancels", async () => {
    const sent = answerStepUp();
    const original = stepUpRequired();
    const action = vi.fn<() => Promise<string>>().mockRejectedValue(original);
    const { user, settled } = await renderProbe([action]);

    await user.click(screen.getByRole("button", { name: "Run 1" }));
    await screen.findByRole("dialog");
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    await waitFor(() => {
      expect(settled).toHaveLength(1);
    });
    expect(settled[0]).toEqual({ status: "failed", error: original });
    expect((settled[0] as { error: unknown }).error).toBe(original);
    expect(action).toHaveBeenCalledTimes(1);
    expect(sent).toHaveLength(0);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("rejects the same way when the owner presses Escape", async () => {
    const original = stepUpRequired();
    const action = vi.fn<() => Promise<string>>().mockRejectedValue(original);
    const { user, settled } = await renderProbe([action]);

    await user.click(screen.getByRole("button", { name: "Run 1" }));
    await screen.findByRole("dialog");
    await user.keyboard("{Escape}");

    await waitFor(() => {
      expect(settled).toHaveLength(1);
    });
    expect((settled[0] as { error: unknown }).error).toBe(original);
    expect(action).toHaveBeenCalledTimes(1);
  });

  it("returns focus to the button that started the action when the dialog closes", async () => {
    answerStepUp();
    const action = vi
      .fn<() => Promise<string>>()
      .mockRejectedValueOnce(stepUpRequired())
      .mockRejectedValueOnce(stepUpRequired())
      .mockResolvedValue("changed");
    const { user, settled } = await renderProbe([action]);
    const trigger = screen.getByRole("button", { name: "Run 1" });

    await user.click(trigger);
    await screen.findByRole("dialog");
    expect(trigger).not.toHaveFocus();
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    expect(trigger).toHaveFocus();

    await user.click(trigger);
    await confirmStepUp(user);
    await waitFor(() => {
      expect(settled.at(-1)).toEqual({ status: "done", value: "changed" });
    });
    expect(trigger).toHaveFocus();
  });

  it("shows one dialog when two actions ask for a step-up at the same time", async () => {
    const sent = answerStepUp();
    const first = vi.fn<() => Promise<string>>().mockRejectedValueOnce(stepUpRequired()).mockResolvedValueOnce("first");
    const second = vi.fn<() => Promise<string>>().mockRejectedValueOnce(stepUpRequired()).mockResolvedValueOnce("second");
    function Both() {
      const stepUp = useStepUp();
      return (
        <Button
          onClick={() => {
            void stepUp.run(first);
            void stepUp.run(second);
          }}
        >
          Run both
        </Button>
      );
    }
    const { user } = await renderFeature(
      <StepUpProvider>
        <Both />
      </StepUpProvider>,
    );

    await user.click(screen.getByRole("button", { name: "Run both" }));
    await screen.findByRole("dialog");
    expect(screen.getAllByRole("dialog")).toHaveLength(1);
    await confirmStepUp(user);

    await waitFor(() => {
      expect(first).toHaveBeenCalledTimes(2);
      expect(second).toHaveBeenCalledTimes(2);
    });
    expect(sent).toHaveLength(1);
  });

  it("answers a throttled step-up with the wait, and keeps the action waiting", async () => {
    answerStepUp(() => problemResponse(429, "rate_limited", {}, { "Retry-After": "45" }));
    const action = vi.fn<() => Promise<string>>().mockRejectedValue(stepUpRequired());
    const { user, settled } = await renderProbe([action]);

    await user.click(screen.getByRole("button", { name: "Run 1" }));
    await confirmStepUp(user);

    expect(await screen.findByRole("alert")).toHaveTextContent("Too many attempts. Try again in 45 seconds.");
    expect(action).toHaveBeenCalledTimes(1);
    expect(settled).toHaveLength(0);
  });

  it("lets a waiting action fail when the page goes away", async () => {
    const original = stepUpRequired();
    const action = vi.fn<() => Promise<string>>().mockRejectedValue(original);
    const { user, settled, unmount } = await renderProbe([action]);

    await user.click(screen.getByRole("button", { name: "Run 1" }));
    await screen.findByRole("dialog");
    unmount();

    await waitFor(() => {
      expect(settled).toHaveLength(1);
    });
    expect((settled[0] as { error: unknown }).error).toBe(original);
  });

  it("needs a provider", () => {
    function Bare() {
      useStepUp();
      return null;
    }
    const error = vi.spyOn(console, "error").mockImplementation(() => undefined);

    expect(() => render(<Bare />)).toThrow("useStepUp needs a StepUpProvider.");

    error.mockRestore();
  });
});
