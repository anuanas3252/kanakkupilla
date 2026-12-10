import { act, render, waitFor } from "@testing-library/react";
import { afterEach, expect } from "vitest";
import { App } from "@/app/App";
import { setSessionExpiredHandler } from "@/app/queryClient";
import { router } from "@/app/router";
import { toast } from "@/shared/ui";

// sonner keeps its toasts in a module-level store, and a Toaster that mounts shows the ones still
// active. Without this, a toast of one test would show in the next.
afterEach(() => {
  toast.dismiss();
});

// The router is one module-level instance that keeps its location between tests, and it takes a
// location from the history only after the app is mounted. So a test mounts the app first and then
// moves the history to the URL. `settledAt` is where the router should end up when it differs from
// `href`, for example after a redirect to sign-in. A load that retries a failed request needs a
// longer `timeout`, because the query client waits a second before the retry.
//
// A 401 on a query ends the session through a handler the providers set, and that handler also sends
// the browser to sign-in. `endsSession: false` takes the handler away, so a test sees only what the
// route itself does.
export async function renderAppAt(
  href: string,
  settledAt: string = href,
  timeout = 1000,
  { endsSession = true }: { endsSession?: boolean } = {},
) {
  const view = render(<App />);
  if (!endsSession) {
    setSessionExpiredHandler(null);
  }
  act(() => {
    router.history.push(href);
  });
  await waitFor(() => {
    expect(router.state.status).toBe("idle");
    expect(router.state.location.href).toBe(settledAt);
  }, { timeout });
  return view;
}
