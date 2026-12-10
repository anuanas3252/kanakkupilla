import { afterEach, describe, expect, it } from "vitest";
import { resetAllStores } from "./reset";
import { useSessionStore } from "./session";

afterEach(() => {
  resetAllStores();
});

describe("useSessionStore", () => {
  it("starts without a CSRF token", () => {
    expect(useSessionStore.getState().csrfToken).toBeNull();
  });

  it("keeps the CSRF token it is given, and forgets it when it is given null", () => {
    useSessionStore.getState().setCsrfToken("csrf-token-for-test");
    expect(useSessionStore.getState().csrfToken).toBe("csrf-token-for-test");

    useSessionStore.getState().setCsrfToken(null);
    expect(useSessionStore.getState().csrfToken).toBeNull();
  });

  it("is registered for the reset that runs at sign-out", () => {
    useSessionStore.getState().setCsrfToken("csrf-token-for-test");

    resetAllStores();

    expect(useSessionStore.getState().csrfToken).toBeNull();
  });
});
