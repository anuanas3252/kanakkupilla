import { createRoute, type ErrorComponentProps, Outlet, redirect } from "@tanstack/react-router";
import { Settings, Sun } from "lucide-react";
import { ApiProblem, sessionQueryOptions } from "@/shared/api";
import { safeRedirect } from "@/shared/navigation/safeRedirect";
import { AppShell, ErrorState, type NavItem } from "@/shared/ui";
import { rootRoute } from "./root";

// The pages of the app that exist. The navigation names no other (DESIGN 8.1).
const NAV: NavItem[] = [
  { to: "/", label: "Today", icon: Sun },
  { to: "/settings/security", label: "Settings", icon: Settings },
];

function AuthenticatedLayout() {
  return (
    <AppShell nav={NAV}>
      <Outlet />
    </AppShell>
  );
}

// The session check failed for a reason other than "not signed in", for example the API is down.
// The page shows fixed words and the correlation ID, never the text of the error (PRD 12.2).
function SessionError({ error }: ErrorComponentProps) {
  return (
    <main className="mx-auto w-full max-w-2xl p-4">
      <ErrorState
        title="Something went wrong"
        nextStep="Reload the page to try again."
        correlationId={error instanceof ApiProblem ? error.correlationId : undefined}
      />
    </main>
  );
}

// The layout of every page behind sign-in (SR-03). Before any child loads, it reads the session
// through the query cache. The read puts the session's CSRF token in the in-memory store, which a
// reload needs because the page cannot read the HttpOnly cookie. A "static" stale time keeps the
// session for the rest of the page's life, so the next page does not ask again. Another 401 ends
// the session where it happens (queryClient.ts).
//
// A 401 here means there is no session. The visitor goes to sign-in with the page they asked for.
// The page goes through safeRedirect, which refuses anything but a same-origin path.
export const authenticatedRoute = createRoute({
  getParentRoute: () => rootRoute,
  id: "_authenticated",
  beforeLoad: async ({ context, location }) => {
    try {
      await context.queryClient.query({ ...sessionQueryOptions(), staleTime: "static" });
    } catch (error) {
      if (error instanceof ApiProblem && error.status === 401) {
        const page = safeRedirect(location.href);
        // The start page is where sign-in goes anyway, so it needs no parameter. A redirect is a
        // thrown object of the router, not an Error.
        // eslint-disable-next-line @typescript-eslint/only-throw-error
        throw redirect({ to: "/sign-in", search: page === "/" ? {} : { redirect: page } });
      }
      throw error;
    }
  },
  component: AuthenticatedLayout,
  errorComponent: SessionError,
});
