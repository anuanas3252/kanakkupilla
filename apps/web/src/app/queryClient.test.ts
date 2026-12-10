import { MutationObserver } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiProblem } from "@/shared/api/problem";
import { sessionQueryKey } from "@/shared/api/sessionQuery";
import { queryClient, setSessionExpiredHandler } from "./queryClient";

class HttpError extends Error {
  readonly status: number;

  constructor(status: number) {
    super(`HTTP ${String(status)}`);
    this.status = status;
  }
}

function problem(status: number): ApiProblem {
  return new ApiProblem({ status, code: status === 401 ? "unauthenticated" : "unavailable", title: "Problem" });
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

describe("queryClient: a 401 on the session query", () => {
  async function failQuery(queryKey: readonly unknown[], error: Error): Promise<void> {
    await expect(queryClient.query({ queryKey, queryFn: () => Promise.reject(error), retry: false })).rejects.toBe(error);
  }

  it("tells the session-expired handler once", async () => {
    const onSessionExpired = vi.fn();
    setSessionExpiredHandler(onSessionExpired);

    await failQuery(sessionQueryKey(), problem(401));

    expect(onSessionExpired).toHaveBeenCalledTimes(1);
  });

  it("does not tell it for a 401 on another query", async () => {
    const onSessionExpired = vi.fn();
    setSessionExpiredHandler(onSessionExpired);

    await failQuery(["ledger", "accounts"], problem(401));

    expect(onSessionExpired).not.toHaveBeenCalled();
  });

  it("does not tell it for another status on the session query", async () => {
    const onSessionExpired = vi.fn();
    setSessionExpiredHandler(onSessionExpired);

    await failQuery(sessionQueryKey(), problem(503));
    await failQuery(sessionQueryKey(), new Error("network"));

    expect(onSessionExpired).not.toHaveBeenCalled();
  });

  it("does nothing when no handler is set", async () => {
    await failQuery(sessionQueryKey(), problem(401));
  });
});
