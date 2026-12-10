import { getSession, getSessionQueryKey } from "@kanakku/api-client";
import { queryOptions } from "@tanstack/react-query";
import { useSessionStore } from "@/shared/stores/session";

// The key of the generated getSession query. Use it, and the helpers of the other generated
// queries, to read or invalidate the cache. Never write a key array by hand.
export function sessionQueryKey() {
  return getSessionQueryKey();
}

// The one place that reads the session. The response body holds the CSRF token (the one sign-in
// returned), and the page cannot read the HttpOnly cookie, so a reload gets the token from here.
// It goes to the in-memory session store, which the API client reads for each unsafe request.
export function sessionQueryOptions() {
  return queryOptions({
    queryKey: sessionQueryKey(),
    queryFn: async ({ signal }) => {
      const { data } = await getSession({ signal, throwOnError: true });
      useSessionStore.getState().setCsrfToken(data.csrf_token);
      return data;
    },
  });
}
