import type { QueryClient } from "@tanstack/react-query";
import { createRootRouteWithContext, Outlet } from "@tanstack/react-router";

// Route loaders and beforeLoad read server data through this client, never through a second cache.
export interface RouterContext {
  queryClient: QueryClient;
}

function RootLayout() {
  return <Outlet />;
}

export const rootRoute = createRootRouteWithContext<RouterContext>()({
  component: RootLayout,
});
