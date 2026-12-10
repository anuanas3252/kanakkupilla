import { QueryClient } from "@tanstack/react-query";

// The one TanStack Query client. It lives in memory only: no persister, ever (FRE-06).

const MAX_QUERY_RETRIES = 1;

// A 401 means the session is gone, so a retry cannot succeed. Any error with `status` counts.
function isUnauthenticated(error: unknown): boolean {
  return typeof error === "object" && error !== null && "status" in error && error.status === 401;
}

function shouldRetryQuery(failureCount: number, error: unknown): boolean {
  return failureCount < MAX_QUERY_RETRIES && !isUnauthenticated(error);
}

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: shouldRetryQuery },
    // The client never sends a command again by itself. The user decides whether to retry.
    mutations: { retry: 0 },
  },
});
