import { QueryClient } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import { closeAllStreams, registerStream } from "@/shared/realtime/registry";
import { registerStoreReset, resetAllStores } from "@/shared/stores/reset";
import { useSessionStore } from "@/shared/stores/session";
import { broadcastSignedOut, listenForSignOut, SESSION_CHANNEL, signOutLocally } from "./signOut";

// Channels and listeners opened by a test are closed in afterEach, so none outlives its test.
const cleanups: Array<() => void> = [];

function otherTab(): BroadcastChannel {
  const channel = new BroadcastChannel(SESSION_CHANNEL);
  cleanups.push(() => {
    channel.close();
  });
  return channel;
}

function listen(onSignedOut: () => void): () => void {
  const stop = listenForSignOut(onSignedOut);
  cleanups.push(stop);
  return stop;
}

afterEach(() => {
  for (const cleanup of cleanups.splice(0)) {
    cleanup();
  }
  closeAllStreams();
  resetAllStores();
  vi.restoreAllMocks();
});

describe("signOutLocally", () => {
  it("clears the query cache, resets stores, and closes streams", () => {
    const queryClient = new QueryClient();
    queryClient.setQueryData(["ledger", "balance"], { value: "12.50" });
    useSessionStore.getState().setCsrfToken("csrf-token-for-test");
    const resetOtherStore = vi.fn();
    registerStoreReset(resetOtherStore);
    const closeStream = vi.fn();
    registerStream(closeStream);

    signOutLocally(queryClient);

    expect(queryClient.getQueryCache().getAll()).toHaveLength(0);
    expect(queryClient.getQueryData(["ledger", "balance"])).toBeUndefined();
    expect(useSessionStore.getState().csrfToken).toBeNull();
    expect(resetOtherStore).toHaveBeenCalledTimes(1);
    expect(closeStream).toHaveBeenCalledTimes(1);
  });

  it("still clears the cache and resets stores when a stream fails to close, then reports it", () => {
    const queryClient = new QueryClient();
    queryClient.setQueryData(["ledger", "balance"], { value: "12.50" });
    useSessionStore.getState().setCsrfToken("csrf-token-for-test");
    registerStream(() => {
      throw new Error("broken stream");
    });

    expect(() => {
      signOutLocally(queryClient);
    }).toThrow(AggregateError);

    expect(queryClient.getQueryCache().getAll()).toHaveLength(0);
    expect(useSessionStore.getState().csrfToken).toBeNull();
  });
});

describe("cross-tab sign-out", () => {
  it("listenForSignOut fires when another tab broadcasts", async () => {
    const onSignedOut = vi.fn();
    listen(onSignedOut);

    // The other tab is a second BroadcastChannel on the same name. It is not the tab's own.
    otherTab().postMessage({ type: "signed-out", tab: "another-tab" });

    await vi.waitFor(() => {
      expect(onSignedOut).toHaveBeenCalledTimes(1);
    });
  });

  it("broadcastSignedOut reaches a second tab", async () => {
    const onOtherTab = vi.fn();
    otherTab().onmessage = onOtherTab;

    broadcastSignedOut();

    await vi.waitFor(() => {
      expect(onOtherTab).toHaveBeenCalledTimes(1);
    });
  });

  it("a tab does not react to its own broadcast", async () => {
    const onSignedOut = vi.fn();
    listen(onSignedOut);

    broadcastSignedOut();
    // A later message from another tab arrives after the first one, so once it has fired the
    // tab's own message would have fired as well.
    otherTab().postMessage({ type: "signed-out", tab: "another-tab" });

    await vi.waitFor(() => {
      expect(onSignedOut).toHaveBeenCalledTimes(1);
    });
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(onSignedOut).toHaveBeenCalledTimes(1);
  });

  it("ignores messages that are not a sign-out notice", async () => {
    const onSignedOut = vi.fn();
    listen(onSignedOut);
    const sender = otherTab();

    for (const message of ["signed-out", null, 42, { type: "other" }, { tab: "another-tab" }, ["signed-out"]]) {
      sender.postMessage(message);
    }
    sender.postMessage({ type: "signed-out", tab: "another-tab" });

    await vi.waitFor(() => {
      expect(onSignedOut).toHaveBeenCalledTimes(1);
    });
  });

  it("stops listening when the returned function is called", async () => {
    const stopped = vi.fn();
    const active = vi.fn();
    listen(stopped)();
    listen(active);

    otherTab().postMessage({ type: "signed-out", tab: "another-tab" });

    await vi.waitFor(() => {
      expect(active).toHaveBeenCalledTimes(1);
    });
    expect(stopped).not.toHaveBeenCalled();
  });
});

describe("browser storage", () => {
  it("writes nothing to Web Storage or cookies across a sign-out cycle", async () => {
    const setItem = vi.spyOn(Storage.prototype, "setItem");
    const queryClient = new QueryClient();
    const onSignedOut = vi.fn();
    listen(onSignedOut);

    useSessionStore.getState().setCsrfToken("csrf-token-for-test");
    queryClient.setQueryData(["auth", "session"], { csrf_token: "csrf-token-for-test" });
    broadcastSignedOut();
    otherTab().postMessage({ type: "signed-out", tab: "another-tab" });
    await vi.waitFor(() => {
      expect(onSignedOut).toHaveBeenCalledTimes(1);
    });
    signOutLocally(queryClient);

    expect(setItem).not.toHaveBeenCalled();
    expect(document.cookie).toBe("");
  });
});
