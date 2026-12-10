import { waitFor } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { configureApiClient } from "@/shared/api/client";
import { ApiProblem } from "@/shared/api/problem";
import { resetAllStores } from "@/shared/stores/reset";
import { useSessionStore } from "@/shared/stores/session";
import { renderAppAt } from "@/test/renderApp";
import { queryClient } from "./queryClient";
import { router } from "./router";
import { endSession } from "./sessionEnd";

function holdSomethingForTheOwner() {
  useSessionStore.getState().setCsrfToken("csrf-token-for-test");
  queryClient.setQueryData(["ledger", "accounts"], { count: 3 });
}

beforeAll(() => {
  configureApiClient({ getCsrfToken: () => useSessionStore.getState().csrfToken });
});

afterEach(() => {
  vi.restoreAllMocks();
  queryClient.clear();
  resetAllStores();
});

describe("endSession", () => {
  it("clears local state and goes to sign-in with the page the owner was on", async () => {
    await renderAppAt("/_design");
    holdSomethingForTheOwner();

    endSession();

    await waitFor(() => {
      expect(router.history.location.href).toBe("/sign-in?redirect=%2F_design");
    });
    expect(queryClient.getQueryData(["ledger", "accounts"])).toBeUndefined();
    expect(useSessionStore.getState().csrfToken).toBeNull();
  });

  it("clears local state but does not push sign-in again when it is already there, and keeps the redirect", async () => {
    await renderAppAt("/sign-in?redirect=%2Fsettings%2Fsecurity");
    holdSomethingForTheOwner();
    const push = vi.spyOn(router.history, "push");

    endSession();

    expect(push).not.toHaveBeenCalled();
    expect(router.history.location.href).toBe("/sign-in?redirect=%2Fsettings%2Fsecurity");
    expect(queryClient.getQueryData(["ledger", "accounts"])).toBeUndefined();
    expect(useSessionStore.getState().csrfToken).toBeNull();
  });

  it("does not push a plain sign-in page again either", async () => {
    await renderAppAt("/sign-in");
    const push = vi.spyOn(router.history, "push");

    endSession();

    expect(push).not.toHaveBeenCalled();
    expect(router.history.location.href).toBe("/sign-in");
  });

  it("does not loop when a query on the sign-in page fails with a 401", async () => {
    await renderAppAt("/sign-in?redirect=%2Fsettings%2Fsecurity");
    const push = vi.spyOn(router.history, "push");
    const gone = new ApiProblem({ status: 401, code: "unauthenticated", title: "Sign in." });

    await expect(
      queryClient.query({ queryKey: ["ledger", "accounts"], queryFn: () => Promise.reject(gone), retry: false }),
    ).rejects.toBe(gone);

    expect(push).not.toHaveBeenCalled();
    expect(router.history.location.href).toBe("/sign-in?redirect=%2Fsettings%2Fsecurity");
  });
});
