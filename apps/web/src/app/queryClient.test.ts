import { MutationObserver } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import { queryClient } from "./queryClient";

class HttpError extends Error {
  readonly status: number;

  constructor(status: number) {
    super(`HTTP ${String(status)}`);
    this.status = status;
  }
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
});

describe("queryClient", () => {
  it("retries a failed query once", async () => {
    expect(await queryCallsUntilFailure(new Error("network"))).toBe(2);
  });

  it("retries a failed query once for a status other than 401", async () => {
    expect(await queryCallsUntilFailure(new HttpError(503))).toBe(2);
  });

  it("never retries a query that failed with 401", async () => {
    expect(await queryCallsUntilFailure(new HttpError(401))).toBe(1);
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
