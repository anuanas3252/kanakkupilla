// Fixtures of the `stack` project: the tests run against the production images behind Caddy, with
// the production security headers.
//
// Every test of the project fails on a CSP violation (SR-24, ADR 0001): `cspViolations` watches
// each page of the test's browsers for `securitypolicyviolation` events and for Chromium's console
// report of a blocked resource, and must be empty when the test ends.
import { type BrowserContext, test as base, expect, type Page } from "@playwright/test";
import { nextRecoveryCode, nextTotpCode, readOwnerState, STACK_ORIGIN } from "./stack";

export { expect };

export type SecondFactor = "totp" | "recovery code";

export interface SignedIn {
  password: string;
  code: string;
  csrfToken: string;
  // The Set-Cookie headers of the sign-in response.
  setCookies: string[];
}

declare global {
  interface Window {
    kanakkuCspViolation?: (report: string) => Promise<void>;
  }
}

async function watchCsp(context: BrowserContext, violations: string[]): Promise<void> {
  await context.exposeBinding("kanakkuCspViolation", ({ page }: { page: Page }, report: string) => {
    violations.push(`${page.url()}: ${report}`);
  });
  await context.addInitScript(() => {
    document.addEventListener("securitypolicyviolation", (event) => {
      const blocked = event.blockedURI === "" ? "an inline resource" : event.blockedURI;
      const where = [event.sourceFile, String(event.lineNumber), String(event.columnNumber)].join(":");
      const source = event.sourceFile === "" ? "" : ` (${where})`;
      void window.kanakkuCspViolation?.(`${event.effectiveDirective} blocked ${blocked}${source}`);
    });
  });
  context.on("console", (message) => {
    if (message.type() === "error" && /content.security.policy/iu.test(message.text())) {
      violations.push(`console: ${message.text()}`);
    }
  });
}

interface StackFixtures {
  // The CSP violations seen so far in this test. The test fails if any is left at its end.
  cspViolations: string[];
  // Opens another browser: a context of its own, so its own cookies and its own session.
  newBrowser: () => Promise<BrowserContext>;
}

export const test = base.extend<StackFixtures>({
  cspViolations: [
    async ({ context }, use) => {
      const violations: string[] = [];
      await watchCsp(context, violations);
      await use(violations);
      expect(violations, "CSP violations").toEqual([]);
    },
    { auto: true },
  ],
  newBrowser: async ({ browser, cspViolations }, use) => {
    const opened: BrowserContext[] = [];
    await use(async () => {
      const context = await browser.newContext({ baseURL: STACK_ORIGIN, ignoreHTTPSErrors: true });
      await watchCsp(context, cspViolations);
      opened.push(context);
      return context;
    });
    await Promise.all(opened.map((context) => context.close()));
  },
});

// Signs the owner in through the sign-in page and waits for Today. A TOTP code comes from the
// shared supply of steps (stack.ts); use "recovery code" where the factor does not matter, to save
// steps. A recovery-code sign-in ends every other session of the owner (ACC-02), so a test that
// needs two sessions signs in with the recovery code first.
export async function signIn(page: Page, factor: SecondFactor): Promise<SignedIn> {
  const owner = readOwnerState();
  await page.goto("/sign-in");
  const form = page.getByRole("form", { name: "Sign in" });
  await form.getByLabel("Login").fill(owner.login);
  await form.getByLabel("Password").fill(owner.password);
  let code: string;
  if (factor === "totp") {
    const totp = await nextTotpCode();
    if (totp.waitedMs > 0) {
      test.info().annotations.push({ type: "totp-wait", description: `${String(totp.waitedMs)} ms` });
    }
    code = totp.code;
    await form.getByLabel("Authenticator code").fill(code);
  } else {
    await form.getByRole("button", { name: "Recovery code" }).click();
    code = nextRecoveryCode();
    await form.getByLabel("Recovery code").fill(code);
  }
  const answer = page.waitForResponse(`${STACK_ORIGIN}/api/v1/auth/sign-in`);
  await form.getByRole("button", { name: "Sign in" }).click();
  const response = await answer;
  expect(response.status(), "the sign-in response").toBe(200);
  const session = (await response.json()) as { csrf_token: string };
  const setCookies = await response.headerValues("set-cookie");
  await expect(page.getByRole("heading", { level: 1, name: "Today" })).toBeVisible();
  return { password: owner.password, code, csrfToken: session.csrf_token, setCookies };
}

// The rows of the sessions table on /settings/security, one per signed-in device.
export function sessionRows(page: Page) {
  return page.getByRole("table", { name: "Signed-in devices" }).locator("tbody").getByRole("row");
}
