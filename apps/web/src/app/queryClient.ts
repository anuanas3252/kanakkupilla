import { matchQuery, QueryCache, QueryClient } from "@tanstack/react-query";
import { ApiProblem } from "@/shared/api/problem";
import { sessionQueryKey } from "@/shared/api/sessionQuery";

// The one TanStack Query client. It lives in memory only: no persister, ever (FRE-06).

const MAX_QUERY_RETRIES = 1;

// A 401 means the session is gone, so a retry cannot succeed.
function isUnauthenticated(error: unknown): boolean {
  return error instanceof ApiProblem && error.status === 401;
}

function shouldRetryQuery(failureCount: number, error: unknown): boolean {
  return failureCount < MAX_QUERY_RETRIES && !isUnauthenticated(error);
}

// What to do when the session query fails with a 401: sign out here, tell the other tabs, and go
// to sign-in. The providers set it. It cannot be imported here, because the router imports this
// file for its context, and the handler needs the router.
let onSessionExpired: (() => void) | null = null;

export function setSessionExpiredHandler(handler: (() => void) | null): void {
  onSessionExpired = handler;
}

export const queryClient = new QueryClient({
  queryCache: new QueryCache({
    onError: (error, query) => {
      // Only the session query ends the session. A 401 from another query, such as a step-up
      // that is required, leaves the session as it is.
      if (isUnauthenticated(error) && matchQuery({ queryKey: sessionQueryKey() }, query)) {
        onSessionExpired?.();
      }
    },
  }),
  defaultOptions: {
    queries: { retry: shouldRetryQuery },
    // The client never sends a command again by itself. The user decides whether to retry.
    mutations: { retry: 0 },
  },
});
