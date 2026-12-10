import { MutationObserver } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiProblem } from "@/shared/api/problem";
import { sessionQueryKey } from "@/shared/api/sessionQuery";
import { resetAllStores } from "@/shared/stores/reset";
import { useSessionStore } from "@/shared/stores/session";
import { queryClient, setSessionExpiredHandler } from "./queryClient";

class HttpError extends Error {
  readonly status: number;

  constructor(status: number) {
    super(`HTTP ${String(status)}`);
    this.status = status;
  }
}

function problem(status: number, code = status === 401 ? "unauthenticated" : "unavailable"): ApiProblem {
  return new ApiProblem({ status, code, title: "Problem" });
}

let probe = 0;

async function queryCallsUntilFailure(error: Error): Promise<number> {
  probe += 1;
  const queryFn = vi.fn(() => Promise.reject(error));
  await expect(
    // retryDelay 0 only skips the wait between attempts. The retry rule is the client default.
    queryClient.query({ queryKey: ["probe", probe], queryFn, retryDelay: 0 }),
  ).rejects.toBe(error);
  return queryFn.mock.calls.length;
}

afterEach(() => {
  queryClient.clear();
  setSessionExpiredHandler(null);
  resetAllStores();
});

describe("queryClient", () => {
  it("retries a failed query once", async () => {
    expect(await queryCallsUntilFailure(new Error("network"))).toBe(2);
  });

  it("retries a failed query once for a status other than 401", async () => {
    expect(await queryCallsUntilFailure(new HttpError(503))).toBe(2);
  });

  it("never retries a query that failed with a 401 problem", async () => {
    expect(await queryCallsUntilFailure(problem(401))).toBe(1);
  });

  it("retries a query once for a problem with another status", async () => {
    expect(await queryCallsUntilFailure(problem(503))).toBe(2);
  });

  it("never retries a mutation", async () => {
    const error = new Error("network");
    const mutationFn = vi.fn(() => Promise.reject(error));
    const observer = new MutationObserver(queryClient, { mutationFn, retryDelay: 0 });
    await expect(observer.mutate()).rejects.toBe(error);
    expect(mutationFn).toHaveBeenCalledTimes(1);
    expect(queryClient.getDefaultOptions().mutations?.retry).toBe(0);
  });
});

describe("queryClient: the session is gone", () => {
  async function failQuery(queryKey: readonly unknown[], error: Error): Promise<void> {
    await expect(queryClient.query({ queryKey, queryFn: () => Promise.reject(error), retry: false })).rejects.toBe(error);
  }

  function handler() {
    const onSessionExpired = vi.fn();
    setSessionExpiredHandler(onSessionExpired);
    return onSessionExpired;
  }

  it("tells the session-expired handler for a 401 unauthenticated on the session query", async () => {
    const onSessionExpired = handler();

    await failQuery(sessionQueryKey(), problem(401));

    expect(onSessionExpired).toHaveBeenCalledTimes(1);
  });

  it("tells it for a 401 unauthenticated on any other query too", async () => {
    const onSessionExpired = handler();

    await failQuery(["ledger", "accounts"], problem(401));

    expect(onSessionExpired).toHaveBeenCalledTimes(1);
  });

  it("does not tell it for a 401 step_up_required: the session is fine, only a step-up is missing", async () => {
    const onSessionExpired = handler();

    await failQuery(["settings", "sessions"], problem(401, "step_up_required"));
    await failQuery(sessionQueryKey(), problem(401, "step_up_required"));

    expect(onSessionExpired).not.toHaveBeenCalled();
  });

  it("does not tell it for a 401 with a code it does not know", async () => {
    const onSessionExpired = handler();

    await failQuery(["ledger", "accounts"], problem(401, "something_else"));

    expect(onSessionExpired).not.toHaveBeenCalled();
  });

  it.each([403, 404, 429, 500, 503])("does not tell it for a %i problem", async (status) => {
    const onSessionExpired = handler();

    await failQuery(sessionQueryKey(), problem(status));
    await failQuery(["ledger", "accounts"], problem(status));

    expect(onSessionExpired).not.toHaveBeenCalled();
  });

  it("does not tell it for a network error or a plain error with a 401 status", async () => {
    const onSessionExpired = handler();

    await failQuery(sessionQueryKey(), new Error("network"));
    await failQuery(["ledger", "accounts"], new HttpError(401));

    expect(onSessionExpired).not.toHaveBeenCalled();
  });

  it("does not tell it for a failed mutation, such as a wrong code on a form", async () => {
    const onSessionExpired = handler();
    const error = problem(401);
    const observer = new MutationObserver(queryClient, { mutationFn: () => Promise.reject(error) });

    await expect(observer.mutate()).rejects.toBe(error);

    expect(onSessionExpired).not.toHaveBeenCalled();
  });

  it("tells it once when several queries fail with a 401 together", async () => {
    const onSessionExpired = handler();
    const error = problem(401);

    await Promise.allSettled([
      queryClient.query({ queryKey: sessionQueryKey(), queryFn: () => Promise.reject(error), retry: false }),
      queryClient.query({ queryKey: ["ledger", "accounts"], queryFn: () => Promise.reject(error), retry: false }),
      queryClient.query({ queryKey: ["settings", "sessions"], queryFn: () => Promise.reject(error), retry: false }),
    ]);
    await failQuery(["ledger", "later"], error);

    expect(onSessionExpired).toHaveBeenCalledTimes(1);
  });

  it("tells it again once a new session has started", async () => {
    const onSessionExpired = handler();
    await failQuery(["ledger", "accounts"], problem(401));
    expect(onSessionExpired).toHaveBeenCalledTimes(1);

    // Signing in, or reading the session after a reload, puts a CSRF token in the session store.
    useSessionStore.getState().setCsrfToken("csrf-token-for-test");
    await failQuery(["ledger", "other"], problem(401));

    expect(onSessionExpired).toHaveBeenCalledTimes(2);
  });

  it("does nothing when no handler is set", async () => {
    await failQuery(sessionQueryKey(), problem(401));
  });
});
