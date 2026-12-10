import { QueryCache, QueryClient } from "@tanstack/react-query";
import { ApiProblem } from "@/shared/api/problem";
import { useSessionStore } from "@/shared/stores/session";

// The one TanStack Query client. It lives in memory only: no persister, ever (FRE-06).

const MAX_QUERY_RETRIES = 1;

// The code of the 401 that means "there is no session". The other 401, `step_up_required`, means
// the session is fine and a recent step-up is missing, so it never ends the session.
const SESSION_GONE_CODE = "unauthenticated";

// A 401 never succeeds on a retry, whatever its code.
function isUnauthorised(error: unknown): boolean {
  return error instanceof ApiProblem && error.status === 401;
}

function isSessionGone(error: unknown): boolean {
  return error instanceof ApiProblem && error.status === 401 && error.code === SESSION_GONE_CODE;
}

function shouldRetryQuery(failureCount: number, error: unknown): boolean {
  return failureCount < MAX_QUERY_RETRIES && !isUnauthorised(error);
}

// What to do when a query fails because the session is gone: sign out here, tell the other tabs,
// and go to sign-in. The providers set it. It cannot be imported here, because the router imports
// this file for its context, and the handler needs the router.
let onSessionExpired: (() => void) | null = null;

// Several queries of one page fail together when the session ends, and the owner is signed out
// once, not once for each of them. The handler runs for the first one. The next one arms it again
// when a new session starts: the session store then gets a CSRF token (sign-in, or a session
// read after a reload).
let sessionEnded = false;

export function setSessionExpiredHandler(handler: (() => void) | null): void {
  onSessionExpired = handler;
  sessionEnded = false;
}

useSessionStore.subscribe((state, previous) => {
  if (state.csrfToken !== null && previous.csrfToken === null) {
    sessionEnded = false;
  }
});

export const queryClient = new QueryClient({
  queryCache: new QueryCache({
    // The cache reports failed queries only. A failed mutation, such as a wrong code on a form,
    // never reaches this handler, so it cannot sign the owner out.
    onError: (error) => {
      if (onSessionExpired === null || sessionEnded || !isSessionGone(error)) {
        return;
      }
      sessionEnded = true;
      onSessionExpired();
    },
  }),
  defaultOptions: {
    queries: { retry: shouldRetryQuery },
    // The client never sends a command again by itself. The user decides whether to retry.
    mutations: { retry: 0 },
  },
});
