import { type AnyRoute, createRoute, createRouter, lazyRouteComponent } from "@tanstack/react-router";
import { rootRoute } from "../routes/root";
import { queryClient } from "./queryClient";

// The code-based route tree. Each page area adds its routes here.
const developmentRoutes: AnyRoute[] = [];

if (import.meta.env.DEV) {
  // The style guide (DESIGN 16) exists only in development builds. Vite replaces
  // import.meta.env.DEV with a constant, so a production build drops this branch, and the
  // dynamic import with it. The bundle then holds no DesignPage code and no style guide markup.
  developmentRoutes.push(
    createRoute({
      getParentRoute: () => rootRoute,
      path: "/_design",
      component: lazyRouteComponent(() => import("../routes/_design/DesignPage"), "DesignPage"),
    }),
  );
}

const routeTree = rootRoute.addChildren(developmentRoutes);

export const router = createRouter({
  routeTree,
  context: { queryClient },
});

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
