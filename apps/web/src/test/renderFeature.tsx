import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import userEvent from "@testing-library/user-event";
import type { ReactElement } from "react";
import { afterEach } from "vitest";
import { Toaster, toast } from "@/shared/ui";
import { renderInRouter } from "./renderInRouter";

// sonner keeps its toasts in a module-level store, and a Toaster that mounts shows the ones still
// active. Without this, a toast of one test would show in the next.
afterEach(() => {
  toast.dismiss();
});

interface RenderFeatureOptions {
  routes?: string[];
  at?: string;
}

// Renders a feature component the way the app mounts it: inside a query client, with the one
// Toaster, and in a small router that knows the pages a feature may send the owner to. The query
// client never retries, so a failing request fails at once.
export async function renderFeature(
  ui: ReactElement,
  { routes = ["/", "/sign-in", "/settings/security"], at = "/settings/security" }: RenderFeatureOptions = {},
) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const user = userEvent.setup();
  const view = await renderInRouter(
    <QueryClientProvider client={queryClient}>
      {ui}
      <Toaster />
    </QueryClientProvider>,
    { routes, at },
  );
  return { ...view, user, queryClient };
}
