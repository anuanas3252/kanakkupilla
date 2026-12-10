import { broadcastSignedOut, signOutLocally } from "@/shared/session/signOut";
import { signInUrl } from "@/shared/session/redirect";
import { queryClient } from "./queryClient";
import { router } from "./router";

// Ends the session in this tab: forgets everything it holds for the owner, then goes to sign-in
// with the page the owner was on. When forgetting fails, the error is reported (it is a bug in a
// stream or a store) and the sign-out goes on, so the owner never stays on a page of the session.
// The sign-in page is a route of a later task, so the path is pushed as a string for now.
export function endSession(): void {
  const here = router.history.location.href;
  try {
    signOutLocally(queryClient);
  } catch (error) {
    reportError(error);
  }
  router.history.push(signInUrl(here));
}

// The session ended in this tab, for example because the API said it is gone. It ends the
// session here and tells the other tabs. A tab that hears the notice calls endSession only, so
// the notice does not bounce between the tabs.
export function expireSession(): void {
  endSession();
  broadcastSignedOut();
}
