// Sign-in, sign-out and session revocation in the browser (ACC-01 to ACC-03, SR-03, SR-23, FRE-06).
import { expect, sessionRows, signIn, test } from "./fixtures";
import { readOwnerState, SESSION_COOKIE, STACK_HOST, STACK_ORIGIN, wrongTotpCode } from "./stack";

const SIGN_IN_PAGE = /\/sign-in(\?|$)/u;

test("sign-in with TOTP reaches Today", async ({ page }) => {
  // A page behind sign-in sends a visitor without a session to sign in first.
  await page.goto("/");
  await expect(page).toHaveURL(`${STACK_ORIGIN}/sign-in`);

  await signIn(page, "totp");

  await expect(page).toHaveURL(`${STACK_ORIGIN}/`);
  await expect(page.getByRole("heading", { level: 1, name: "Today" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Settings", exact: true })).toBeVisible();
});

test("wrong code shows the generic failure and sets no cookie", async ({ page, context }) => {
  const owner = readOwnerState();
  await page.goto("/sign-in");
  const form = page.getByRole("form", { name: "Sign in" });
  await form.getByLabel("Login").fill(owner.login);
  await form.getByLabel("Password").fill(owner.password);
  await form.getByLabel("Authenticator code").fill(wrongTotpCode());
  const answer = page.waitForResponse(`${STACK_ORIGIN}/api/v1/auth/sign-in`);
  await form.getByRole("button", { name: "Sign in" }).click();

  const response = await answer;
  expect(response.status()).toBe(401);
  expect(response.headers()["content-type"]).toBe("application/problem+json");
  expect(await response.json()).toMatchObject({ status: 401, code: "unauthenticated", detail: "Sign-in failed." });
  expect(response.headers()["set-cookie"]).toBeUndefined();

  await expect(page.getByRole("alert")).toContainText("Sign-in failed. Check your details and try again.");
  await expect(page).toHaveURL(`${STACK_ORIGIN}/sign-in`);
  expect(await context.cookies()).toEqual([]);
});

test("revoke all others signs out the second browser on its next navigation (ACC-03)", async ({
  page,
  newBrowser,
}) => {
  // The second browser signs in first: a recovery-code sign-in ends every other session.
  const second = await (await newBrowser()).newPage();
  await signIn(second, "recovery code");
  await signIn(page, "totp");

  await page.goto("/settings/security");
  await expect(sessionRows(page)).toHaveCount(2);
  await page.getByRole("button", { name: "Sign out other devices" }).click();
  await expect(page.getByText("Other devices were signed out.")).toBeVisible();
  await expect(sessionRows(page)).toHaveCount(1);
  await expect(sessionRows(page)).toContainText("This device");

  // The second browser still shows Today. Its next navigation needs the API, which refuses the
  // revoked session, so it lands on sign-in.
  await second.getByRole("link", { name: "Settings", exact: true }).click();
  await expect(second).toHaveURL(SIGN_IN_PAGE);
  await expect(second.getByRole("form", { name: "Sign in" })).toBeVisible();
  expect((await second.request.get("/api/v1/auth/session")).status()).toBe(401);
  // This browser keeps its session.
  expect((await page.request.get("/api/v1/auth/session")).status()).toBe(200);
});

test("sign-out in one tab clears the other", async ({ page, context }) => {
  await signIn(page, "recovery code");
  const other = await context.newPage();
  await other.goto("/settings/security");
  await expect(sessionRows(other)).toHaveCount(1);
  // A reload would clear this mark.
  await other.evaluate(() => {
    document.documentElement.dataset.e2eNoReload = "yes";
  });

  await page.goto("/settings/security");
  await page.getByRole("button", { name: "Sign out", exact: true }).click();

  // Within 2 seconds of the click, without a reload: the other tab heard the sign-out.
  await expect(other).toHaveURL(SIGN_IN_PAGE, { timeout: 2_000 });
  await expect(other.getByRole("table", { name: "Signed-in devices" })).toHaveCount(0, { timeout: 2_000 });
  expect(await other.evaluate(() => document.documentElement.dataset.e2eNoReload)).toBe("yes");
  await expect(page).toHaveURL(SIGN_IN_PAGE);
  expect((await page.request.get("/api/v1/auth/session")).status()).toBe(401);
});

test("recovery code sign-in revokes other sessions", async ({ page, newBrowser }) => {
  await signIn(page, "totp");

  const recovering = await (await newBrowser()).newPage();
  await signIn(recovering, "recovery code");
  await expect(recovering).toHaveURL(`${STACK_ORIGIN}/`);
  await expect(recovering.getByRole("heading", { level: 1, name: "Today" })).toBeVisible();

  // The session from before the recovery is gone: its next navigation lands on sign-in.
  await page.getByRole("link", { name: "Settings", exact: true }).click();
  await expect(page).toHaveURL(SIGN_IN_PAGE);
  expect((await page.request.get("/api/v1/auth/session")).status()).toBe(401);
});

test("nothing is stored in Web Storage after sign-in", async ({ page }) => {
  const storage = () => page.evaluate(() => ({ local: localStorage.length, session: sessionStorage.length }));

  await signIn(page, "totp");
  expect(await storage()).toEqual({ local: 0, session: 0 });

  await page.getByRole("link", { name: "Settings", exact: true }).click();
  await expect(sessionRows(page).filter({ hasText: "This device" })).toHaveCount(1);
  expect(await storage()).toEqual({ local: 0, session: 0 });

  // A reload reads the session again from the cookie, and still stores nothing.
  await page.reload();
  await expect(sessionRows(page).filter({ hasText: "This device" })).toHaveCount(1);
  expect(await storage()).toEqual({ local: 0, session: 0 });
});

test("sign-in sets only the __Host- session cookie and puts no secret in a URL", async ({ page, context }) => {
  // Every URL the browser asked for or showed, including history entries the app pushed.
  const urls: string[] = [];
  context.on("request", (request) => urls.push(request.url()));
  page.on("framenavigated", (frame) => urls.push(frame.url()));

  const signedIn = await signIn(page, "totp");
  await page.getByRole("link", { name: "Settings", exact: true }).click();
  await expect(sessionRows(page).filter({ hasText: "This device" })).toHaveCount(1);

  // The one cookie the API set: __Host- needs Secure and Path=/ and forbids Domain.
  expect(signedIn.setCookies).toHaveLength(1);
  const [name, ...attributes] = (signedIn.setCookies[0] ?? "").split(";").map((part) => part.trim().toLowerCase());
  expect(name?.startsWith(`${SESSION_COOKIE.toLowerCase()}=`)).toBe(true);
  expect(attributes).toEqual(expect.arrayContaining(["secure", "httponly", "samesite=lax", "path=/"]));
  expect(attributes.filter((attribute) => attribute.startsWith("domain"))).toEqual([]);

  // The browser holds that cookie and no other, host-only (no Domain).
  const cookies = await context.cookies();
  expect(cookies.map((cookie) => cookie.name)).toEqual([SESSION_COOKIE]);
  expect(cookies[0]).toMatchObject({ domain: STACK_HOST, path: "/", secure: true, httpOnly: true, sameSite: "Lax" });

  expect(urls.length).toBeGreaterThan(0);
  // Booleans, so that a failure names the secret and never prints it or the URL that holds it.
  const secrets = { password: signedIn.password, "CSRF token": signedIn.csrfToken };
  for (const url of urls) {
    const parsed = new URL(url);
    for (const [kind, secret] of Object.entries(secrets)) {
      const leaked = url.includes(secret) || url.includes(encodeURIComponent(secret));
      expect(leaked, `the ${kind} is in a URL the page used`).toBe(false);
    }
    // Six digits can occur in an asset name by chance, so the code is looked for where a form or
    // a redirect would put it: the query, the fragment, or a whole path segment.
    const codeLeaked =
      (parsed.search + parsed.hash).includes(signedIn.code) || parsed.pathname.split("/").includes(signedIn.code);
    expect(codeLeaked, "the TOTP code is in a URL the page used").toBe(false);
  }
});
