import { act, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { queryClient } from "@/app/queryClient";
import { router } from "@/app/router";
import { configureApiClient } from "@/shared/api/client";
import { resetAllStores } from "@/shared/stores/reset";
import { useSessionStore } from "@/shared/stores/session";
import { renderAppAt } from "@/test/renderApp";
import { problemResponse, SESSION, unauthenticated } from "@/test/problemResponse";
import { setUpMockServer } from "@/test/server";

const server = setUpMockServer();

const SESSION_URL = "/api/v1/auth/session";
const SESSIONS_URL = "/api/v1/auth/sessions";

// Answers the session read, and counts the reads.
function answerSession(respond: () => Response = () => HttpResponse.json(SESSION)): { reads: number } {
  const counter = { reads: 0 };
  server.use(
    http.get(SESSION_URL, () => {
      counter.reads += 1;
      return respond();
    }),
    http.get(SESSIONS_URL, () => HttpResponse.json({ items: [] })),
  );
  return counter;
}

beforeAll(() => {
  configureApiClient({ getCsrfToken: () => useSessionStore.getState().csrfToken });
});

afterEach(() => {
  queryClient.clear();
  resetAllStores();
});

describe("the authenticated layout", () => {
  it("reads the session before it shows a page, and keeps the CSRF token in memory", async () => {
    answerSession();

    await renderAppAt("/");

    expect(await screen.findByRole("heading", { level: 1, name: "Today" })).toBeVisible();
    expect(useSessionStore.getState().csrfToken).toBe(SESSION.csrf_token);
  });

  it("reads the session once, then trusts it for the next pages", async () => {
    const session = answerSession();
    await renderAppAt("/");

    await act(async () => {
      await router.navigate({ to: "/settings/security" });
    });
    await act(async () => {
      await router.navigate({ to: "/" });
    });

    expect(await screen.findByRole("heading", { level: 1, name: "Today" })).toBeVisible();
    expect(session.reads).toBe(1);
  });

  it("sends a visitor with no session to sign-in, with the page they asked for", async () => {
    const session = answerSession(unauthenticated);

    await renderAppAt("/settings/security", "/sign-in?redirect=%2Fsettings%2Fsecurity");

    expect(await screen.findByRole("heading", { level: 1, name: "Sign in" })).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Security" })).toBeNull();
    expect(session.reads).toBe(1);
    expect(useSessionStore.getState().csrfToken).toBeNull();
  });

  it("sends a visitor of the start page to plain sign-in, which needs no redirect", async () => {
    answerSession(unauthenticated);

    await renderAppAt("/", "/sign-in");

    expect(await screen.findByRole("heading", { level: 1, name: "Sign in" })).toBeVisible();
  });

  it("keeps the query string of the page they asked for, encoded", async () => {
    answerSession(unauthenticated);

    await renderAppAt("/settings/security?tab=codes", "/sign-in?redirect=%2Fsettings%2Fsecurity%3Ftab%3Dcodes");
  });

  describe("the redirect of the layout, when no handler ends the session", () => {
    it("sends the visitor to sign-in with the page they asked for", async () => {
      answerSession(unauthenticated);

      await renderAppAt("/settings/security?tab=codes", "/sign-in?redirect=%2Fsettings%2Fsecurity%3Ftab%3Dcodes", 1000, {
        endsSession: false,
      });

      expect(router.state.location.search).toEqual({ redirect: "/settings/security?tab=codes" });
    });

    it("sends the visitor of the start page to plain sign-in", async () => {
      answerSession(unauthenticated);

      await renderAppAt("/", "/sign-in", 1000, { endsSession: false });
    });
  });

  // The router writes the search of a page itself, encoded, so only a hash can reach the layout with
  // a raw double slash or backslash. The sign-out handler reads the raw address of the browser.
  describe.each([
    [
      "with the sign-out handler",
      true,
      [
        "/settings/security?next=//evil.example",
        "/settings/security?next=https://evil.example",
        "/settings/security#//evil.example",
        "/settings/security#\\evil.example",
      ],
    ],
    [
      "with the redirect of the layout alone",
      false,
      ["/settings/security#//evil.example", "/settings/security#\\evil.example"],
    ],
  ])("a page they asked for that holds a double slash or a backslash, %s", (_name, endsSession, hrefs) => {
    it.each(hrefs)("goes to sign-in with no redirect: %s", async (href) => {
      answerSession(unauthenticated);

      await renderAppAt(href, "/sign-in", 1000, { endsSession });

      expect(router.state.location.search).toEqual({});
    });
  });

  it("shows an error, not the page and not a redirect, when the session cannot be read", async () => {
    answerSession(() => problemResponse(503, "unavailable", { title: "Maintenance" }));

    await renderAppAt("/settings/security", "/settings/security", 5000);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Something went wrong");
    expect(alert).toHaveTextContent("corr-1");
    expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
    expect(router.state.location.pathname).toBe("/settings/security");
  });

  it("shows the same error when the network fails", async () => {
    answerSession(() => HttpResponse.error());

    await renderAppAt("/", "/", 5000);

    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong");
  });
});

describe("the navigation", () => {
  it("names only the pages that exist: Today and Settings", async () => {
    answerSession();
    await renderAppAt("/");
    await screen.findByRole("heading", { level: 1, name: "Today" });

    for (const name of ["Main", "Main tabs"]) {
      const links = within(screen.getByRole("navigation", { name })).getAllByRole("link");
      expect(links.map((link) => link.textContent)).toEqual(["Today", "Settings"]);
      expect(links.map((link) => link.getAttribute("href"))).toEqual(["/", "/settings/security"]);
    }
  });

  it("marks the page the owner is on", async () => {
    answerSession();
    await renderAppAt("/settings/security");
    await screen.findByRole("heading", { level: 1, name: "Security" });

    const sidebar = screen.getByRole("navigation", { name: "Main" });
    expect(within(sidebar).getByRole("link", { name: "Settings" })).toHaveAttribute("aria-current", "page");
    expect(within(sidebar).getByRole("link", { name: "Today" })).not.toHaveAttribute("aria-current");
  });

  it("wraps each page in one main landmark", async () => {
    answerSession();
    await renderAppAt("/");

    await screen.findByRole("heading", { level: 1, name: "Today" });
    expect(screen.getAllByRole("main")).toHaveLength(1);
  });
});

describe("a session that ends while the owner is on a page", () => {
  it("signs out and goes to sign-in on the first 401 of any query", async () => {
    answerSession();
    server.use(http.get(SESSIONS_URL, unauthenticated));
    await renderAppAt("/");
    await screen.findByRole("heading", { level: 1, name: "Today" });

    await act(async () => {
      await router.navigate({ to: "/settings/security" });
    });

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/sign-in");
    });
    expect(router.state.location.search).toEqual({ redirect: "/settings/security" });
    expect(useSessionStore.getState().csrfToken).toBeNull();
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0);
  });
});
