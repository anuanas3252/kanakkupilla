import { createRoute, createRouter, lazyRouteComponent } from "@tanstack/react-router";
import { signInRoute } from "../routes/auth/signIn";
import { rootRoute } from "../routes/root";
import { queryClient } from "./queryClient";

// The code-based route tree. The routes below are tuples, not AnyRoute[], so each route keeps its
// own type and the registered router has typed `Link to`, `useNavigate` and search params.

// The routes of the app. Each page area adds its routes here.
const appRoutes = [signInRoute] as const;

function createDesignRoute() {
  return createRoute({
    getParentRoute: () => rootRoute,
    path: "/_design",
    component: lazyRouteComponent(() => import("../routes/_design/DesignPage"), "DesignPage"),
  });
}

// The style guide (DESIGN 16) exists only in development builds. Vite replaces
// import.meta.env.DEV with a constant, so a production build drops this branch, and the
// dynamic import with it. The bundle then holds no DesignPage code and no style guide markup.
// The route is added apart from the app routes, so it never changes their types.
const routeTree = import.meta.env.DEV
  ? rootRoute.addChildren([...appRoutes, createDesignRoute()])
  : rootRoute.addChildren(appRoutes);

export const router = createRouter({
  routeTree,
  context: { queryClient },
});

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
