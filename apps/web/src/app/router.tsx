import { createRouter } from "@tanstack/react-router";
import { rootRoute } from "../routes/root";
import { queryClient } from "./queryClient";

// The code-based route tree. Each page area adds its routes here.
const routeTree = rootRoute.addChildren([]);

export const router = createRouter({
  routeTree,
  context: { queryClient },
});

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
