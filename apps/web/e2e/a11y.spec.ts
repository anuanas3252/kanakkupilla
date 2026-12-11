// Accessibility of the M0 pages in the production build (UX, WCAG 2.2 AA): axe finds nothing.
import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { expect, sessionRows, signIn, test } from "./fixtures";

const WCAG_TAGS = ["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"];

// One line per violation, with the elements it found, so a failure says what to fix.
async function axeViolations(page: Page): Promise<string[]> {
  const results = await new AxeBuilder({ page }).withTags(WCAG_TAGS).analyze();
  return results.violations.map(
    (violation) =>
      `${violation.id} (${violation.impact ?? "no impact"}): ${violation.nodes.map((node) => node.target.join(" ")).join(", ")}`,
  );
}

test("axe finds no violations on /sign-in", async ({ page }) => {
  await page.goto("/sign-in");
  await expect(page.getByRole("form", { name: "Sign in" })).toBeVisible();

  expect(await axeViolations(page)).toEqual([]);
});

test("axe finds no violations on /", async ({ page }) => {
  await signIn(page, "recovery code");

  expect(await axeViolations(page)).toEqual([]);
});

test("axe finds no violations on /settings/security", async ({ page }) => {
  await signIn(page, "recovery code");
  await page.goto("/settings/security");
  await expect(sessionRows(page)).toHaveCount(1);

  expect(await axeViolations(page)).toEqual([]);
});
