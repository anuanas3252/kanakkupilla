// The security headers that Caddy sends (SR-24, Global Constraints "Caddy headers"), and the
// redirect from plain HTTP (SEC-02). Requests only, no browser page.
import { type APIResponse, expect, test } from "@playwright/test";
import { SECURITY_HEADERS, STACK_HOST, STACK_HTTP_ORIGIN } from "./stack";

// Each header comes exactly once, with exactly the value of the Global Constraints.
function expectSecurityHeaders(response: APIResponse): void {
  const headers = response.headersArray();
  for (const [name, value] of Object.entries(SECURITY_HEADERS)) {
    const values = headers.filter((header) => header.name.toLowerCase() === name).map((header) => header.value);
    expect(values, `${name} on ${response.url()}`).toEqual([value]);
  }
}

test("/ and /api/v1/auth/session carry the exact Global Constraints header values", async ({ request }) => {
  const page = await request.get("/");
  expect(page.status()).toBe(200);
  expect(page.headers()["content-type"]).toContain("text/html");
  expectSecurityHeaders(page);

  const session = await request.get("/api/v1/auth/session");
  expect(session.status()).toBe(401);
  expectSecurityHeaders(session);
});

test("an error response of the API carries them too", async ({ request }) => {
  const response = await request.get("/api/v1/nope");

  expect(response.status()).toBe(404);
  expect(response.headers()["content-type"]).toBe("application/problem+json");
  expectSecurityHeaders(response);
});

test("http:// redirects to https:// (SEC-02)", async ({ request }) => {
  const response = await request.get(`${STACK_HTTP_ORIGIN}/sign-in`, { maxRedirects: 0 });

  expect([301, 308]).toContain(response.status());
  // The redirect is checked, not followed: Caddy sends the public port, 443, which the e2e stack
  // does not publish.
  const location = new URL(response.headers().location ?? "");
  expect(location.protocol).toBe("https:");
  expect(location.hostname).toBe(STACK_HOST);
  expect(location.pathname).toBe("/sign-in");
});
