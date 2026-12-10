import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { configureApiClient } from "@/shared/api/client";
import { resetAllStores } from "@/shared/stores/reset";
import { useSessionStore } from "@/shared/stores/session";
import { problemResponse } from "@/test/problemResponse";
import { renderFeature } from "@/test/renderFeature";
import { setUpMockServer } from "@/test/server";
import { SessionsTable } from "./SessionsTable";

const server = setUpMockServer();

const LIST = "/api/v1/auth/sessions";
const REVOKE_ALL = "/api/v1/auth/sessions/revoke-all";

const CURRENT = {
  session_id: "0198f0a0-0000-7000-8000-000000000001",
  current: true,
  created_at: "2026-12-10T12:00:00Z",
  last_seen_at: "2026-12-10T13:30:00Z",
  user_agent_class: "desktop",
};
const PHONE = {
  session_id: "0198f0a0-0000-7000-8000-000000000002",
  current: false,
  created_at: "2026-12-09T12:00:00Z",
  last_seen_at: "2026-12-09T18:00:00Z",
  user_agent_class: "mobile",
};
const OTHER = {
  session_id: "0198f0a0-0000-7000-8000-000000000003",
  current: false,
  created_at: "2026-12-08T12:00:00Z",
  last_seen_at: "2026-12-08T12:00:00Z",
  user_agent_class: "other",
};

// Serves the list from `items`, which a revoke may change, and records what was asked.
function serveList(items: unknown[]) {
  const log = { lists: 0, revokes: [] as unknown[], csrf: [] as (string | null)[] };
  const state = { items };
  server.use(
    http.get(LIST, () => {
      log.lists += 1;
      return HttpResponse.json({ items: state.items });
    }),
  );
  return { log, state };
}

function rowOf(text: string): HTMLElement {
  const row = screen.getByText(text).closest("tr");
  if (row === null) {
    throw new Error(`No row holds ${text}.`);
  }
  return row;
}

beforeAll(() => {
  configureApiClient({ getCsrfToken: () => useSessionStore.getState().csrfToken });
});

beforeEach(() => {
  useSessionStore.getState().setCsrfToken("csrf-token-for-test");
});

afterEach(() => {
  vi.restoreAllMocks();
  resetAllStores();
});

describe("SessionsTable", () => {
  it('labels the current session "This device" and revokes others then refetches', async () => {
    const { log, state } = serveList([CURRENT, PHONE, OTHER]);
    let finishRevoke: () => void = () => undefined;
    const revokeHeld = new Promise<void>((resolve) => {
      finishRevoke = resolve;
    });
    server.use(
      http.post(REVOKE_ALL, async ({ request }) => {
        log.revokes.push(await request.json());
        log.csrf.push(request.headers.get("X-CSRF-Token"));
        await revokeHeld;
        state.items = [CURRENT];
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const { user } = await renderFeature(<SessionsTable />);

    expect(await screen.findByText("This device")).toBeVisible();
    expect(screen.getAllByText("This device")).toHaveLength(1);
    expect(within(rowOf("This device")).getByText("Computer")).toBeVisible();
    expect(within(rowOf("Phone or tablet")).queryByText("This device")).toBeNull();
    expect(screen.getAllByRole("row")).toHaveLength(4);

    await user.click(screen.getByRole("button", { name: "Sign out other devices" }));

    // No optimistic removal: both other sessions stay until the API has answered and the list is read again.
    await waitFor(() => {
      expect(log.revokes).toHaveLength(1);
    });
    expect(screen.getByText("Phone or tablet")).toBeVisible();
    expect(screen.getByText("Other device")).toBeVisible();
    expect(log.lists).toBe(1);

    finishRevoke();

    await waitFor(() => {
      expect(screen.queryByText("Phone or tablet")).toBeNull();
    });
    expect(log.lists).toBe(2);
    expect(screen.getAllByRole("row")).toHaveLength(2);
    expect(screen.getByText("This device")).toBeVisible();
    // It keeps the caller's own session, and sends the CSRF token of the session.
    expect(log.revokes).toEqual([{ keep_current: true }]);
    expect(log.csrf).toEqual(["csrf-token-for-test"]);
    expect(await screen.findByText("Other devices were signed out.")).toBeVisible();
  });

  it("has nothing to sign out when this device is the only one", async () => {
    serveList([CURRENT]);
    await renderFeature(<SessionsTable />);

    expect(await screen.findByText("This device")).toBeVisible();
    expect(screen.getByRole("button", { name: "Sign out other devices" })).toBeDisabled();
  });

  it("shows the time of each session as text, with the instant in the time element", async () => {
    serveList([CURRENT, PHONE]);
    await renderFeature(<SessionsTable />);

    await screen.findByText("This device");
    const row = rowOf("This device");
    const times = within(row).getAllByText(/Dec 2026/u);
    expect(times).toHaveLength(2);
    expect(times[0]?.tagName).toBe("TIME");
    expect(times[0]).toHaveAttribute("datetime", CURRENT.created_at);
    expect(times[1]).toHaveAttribute("datetime", CURRENT.last_seen_at);
    expect(times[0]?.textContent).toContain("10 Dec 2026");
  });

  it("shows a device class it does not know as text, never as markup", async () => {
    const hostile = '<img src=x onerror="alert(1)"><script>alert(2)</script>';
    serveList([CURRENT, { ...PHONE, user_agent_class: hostile }]);
    const { container } = await renderFeature(<SessionsTable />);

    expect(await screen.findByText(hostile)).toBeVisible();
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("script")).toBeNull();
    expect(screen.queryByRole("img")).toBeNull();
  });

  it("keeps the list and says so when signing out the other devices fails", async () => {
    const { log } = serveList([CURRENT, PHONE]);
    server.use(http.post(REVOKE_ALL, () => problemResponse(500, "unexpected_error")));
    const { user } = await renderFeature(<SessionsTable />);
    await screen.findByText("This device");

    await user.click(screen.getByRole("button", { name: "Sign out other devices" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong. Try again.");
    expect(screen.getByText("Phone or tablet")).toBeVisible();
    expect(screen.getByRole("button", { name: "Sign out other devices" })).toBeEnabled();
    expect(log.lists).toBe(1);
  });

  it("shows the wait when the API throttles the request", async () => {
    serveList([CURRENT, PHONE]);
    server.use(http.post(REVOKE_ALL, () => problemResponse(429, "rate_limited", {}, { "Retry-After": "12" })));
    const { user } = await renderFeature(<SessionsTable />);
    await screen.findByText("This device");

    await user.click(screen.getByRole("button", { name: "Sign out other devices" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Too many attempts. Try again in 12 seconds.");
  });

  it("says so when the list cannot be read, and shows nothing of the server's own words", async () => {
    server.use(http.get(LIST, () => problemResponse(500, "unexpected_error", { title: "Secret server words" })));
    await renderFeature(<SessionsTable />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Could not load your sessions. Reload the page to try again.");
    expect(document.body.textContent).not.toContain("Secret server words");
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("names the table and its columns", async () => {
    serveList([CURRENT]);
    await renderFeature(<SessionsTable />);

    const table = await screen.findByRole("table", { name: "Signed-in devices" });
    expect(within(table).getAllByRole("columnheader").map((header) => header.textContent)).toEqual([
      "Device",
      "Signed in",
      "Last active",
    ]);
    expect(screen.getByRole("heading", { level: 2, name: "Sessions" })).toBeVisible();
  });
});
