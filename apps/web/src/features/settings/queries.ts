import { getSessionQueryKey, listSessionsOptions, listSessionsQueryKey } from "@kanakku/api-client";
import type { QueryClient } from "@tanstack/react-query";

// The list of the owner's live sessions. The generated options carry the key and the request.
export function sessionsQueryOptions() {
  return listSessionsOptions();
}

// Reads the session list again. A change of credentials or a revoke ends the other sessions on the
// server, so the list on the page is stale. The page never edits the list by hand (FRE-07): it
// asks the API again. The promise ends when the list on the page has been read again.
export function refetchSessionList(queryClient: QueryClient): Promise<void> {
  return queryClient.invalidateQueries({ queryKey: listSessionsQueryKey() });
}

// Marks the current session stale: a step-up changes the end of its step-up window.
export function invalidateSession(queryClient: QueryClient): Promise<void> {
  return queryClient.invalidateQueries({ queryKey: getSessionQueryKey() });
}
