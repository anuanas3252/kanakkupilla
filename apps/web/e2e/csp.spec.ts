// The strict CSP holds in the browser (SR-24, ADR 0001). Caddy sends no `style-src`, so Chromium
// blocks every <style> element that a script adds. sonner (toasts) and react-style-singleton
// (the scroll lock of a Radix modal) would add one; pnpm patches stop them. This is the runtime
// proof on the production bundle: a toast and the step-up dialog on screen, and no violation.
// The one injector ADR 0001 accepts, react-dom's hoistable <style>, never runs (the app renders no
// such element), so no violation is allowed.
import { expect, sessionRows, signIn, test } from "./fixtures";
import { SECURITY_HEADERS } from "./stack";

test("the CSP blocks a style element that a script adds, and the guard reports it", async ({
  page,
  cspViolations,
}) => {
  await page.goto("/sign-in");
  await page.evaluate(() => {
    const style = document.createElement("style");
    style.textContent = "body { outline: 3px solid; }";
    document.head.append(style);
  });

  await expect.poll(() => cspViolations.join("\n")).toContain("style-src-elem");
  await expect(page.locator("body")).toHaveCSS("outline-style", "none");
  // Seen and checked: the guard of this test is clear again.
  cspViolations.splice(0);
});

test("a toast and the step-up dialog show with no CSP violation", async ({ page, newBrowser, cspViolations }) => {
  // Two sessions, so "Sign out other devices" has something to do. The recovery code goes first:
  // a recovery-code sign-in ends every other session.
  const second = await (await newBrowser()).newPage();
  await signIn(second, "recovery code");
  await signIn(page, "totp");

  const served = await page.goto("/settings/security");
  expect(served?.headers()["content-security-policy"]).toBe(SECURITY_HEADERS["content-security-policy"]);
  await expect(sessionRows(page)).toHaveCount(2);

  // A sonner toast. Its rules come from the built stylesheet, so the list is laid out.
  await page.getByRole("button", { name: "Sign out other devices" }).click();
  await expect(page.getByText("Other devices were signed out.")).toBeVisible();
  await expect(page.locator("[data-sonner-toaster]")).toHaveCSS("position", "fixed");

  // A Radix modal Dialog. The session has no step-up yet (sign-in does not give one), so the API
  // asks for it and the step-up dialog opens. Its scroll lock lives in an adopted stylesheet.
  await page.getByRole("button", { name: "Make new recovery codes" }).click();
  const dialog = page.getByRole("dialog", { name: "Confirm it is you" });
  await expect(dialog).toBeVisible();
  await expect(page.locator("body")).toHaveCSS("overflow", "hidden");
  expect(await page.evaluate(() => document.adoptedStyleSheets.length)).toBeGreaterThan(0);

  // Cancel: no credential changes here.
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  expect(cspViolations).toEqual([]);
});
