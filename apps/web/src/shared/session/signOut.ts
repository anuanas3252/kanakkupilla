import type { QueryClient } from "@tanstack/react-query";
import { callAll } from "@/shared/lib/callAll";
import { closeAllStreams } from "@/shared/realtime/registry";
import { resetAllStores } from "@/shared/stores/reset";

// The browser channel that tabs of this app use to tell each other that the session ended.
export const SESSION_CHANNEL = "kanakku-session";

const SIGNED_OUT = "signed-out";

// A BroadcastChannel hears the messages of every other channel object of the same name, including
// another object in this tab. This id lets a tab ignore its own notice.
const TAB_ID = crypto.randomUUID();

// Forgets everything this tab holds for the signed-in owner: it closes the live streams, clears
// the query cache, and resets the stores. Each step runs even when another one throws, then the
// errors are thrown together, so a failure never leaves data behind.
export function signOutLocally(queryClient: QueryClient): void {
  callAll([
    closeAllStreams,
    () => {
      queryClient.clear();
    },
    resetAllStores,
  ]);
}

// Tells the other tabs that the session ended. The message holds no data about the owner.
export function broadcastSignedOut(): void {
  const channel = new BroadcastChannel(SESSION_CHANNEL);
  channel.postMessage({ type: SIGNED_OUT, tab: TAB_ID });
  channel.close();
}

function isNoticeFromAnotherTab(data: unknown): boolean {
  if (typeof data !== "object" || data === null || !("type" in data) || data.type !== SIGNED_OUT) {
    return false;
  }
  return !("tab" in data) || data.tab !== TAB_ID;
}

// Calls `onSignedOut` when another tab broadcasts a sign-out. It returns a function that stops
// listening.
export function listenForSignOut(onSignedOut: () => void): () => void {
  const channel = new BroadcastChannel(SESSION_CHANNEL);
  channel.onmessage = (event: MessageEvent<unknown>) => {
    if (isNoticeFromAnotherTab(event.data)) {
      onSignedOut();
    }
  };
  return () => {
    channel.close();
  };
}
