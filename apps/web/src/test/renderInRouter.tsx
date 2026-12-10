import { render, waitFor } from "@testing-library/react";
import {
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
  RouterProvider,
} from "@tanstack/react-router";
import type { ReactElement } from "react";

interface RenderInRouterOptions {
  // Paths the test router knows. Each one renders nothing: the test cares about `ui`.
  routes?: string[];
  // The location the memory history starts at.
  at?: string;
}

// Renders `ui` as the root layout of a small memory router, so components that use `Link` work.
// It resolves once the router has loaded the starting location, with the render result and the
// router, so a test can read where a component sent the user.
export async function renderInRouter(ui: ReactElement, { routes = ["/"], at = "/" }: RenderInRouterOptions = {}) {
  const rootRoute = createRootRoute({ component: () => ui });
  const children = routes.map((path) =>
    createRoute({ getParentRoute: () => rootRoute, path, component: () => null }),
  );
  const router = createRouter({
    routeTree: rootRoute.addChildren(children),
    history: createMemoryHistory({ initialEntries: [at] }),
  });
  const result = render(<RouterProvider router={router} />);
  await waitFor(() => {
    if (router.state.resolvedLocation?.pathname !== at) {
      throw new Error(`The router has not loaded ${at} yet.`);
    }
  });
  return { ...result, router };
}
