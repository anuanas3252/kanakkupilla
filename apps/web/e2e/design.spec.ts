// The style guide at /_design (DESIGN 16, DS-20): what it looks like at the desktop and phone
// widths, and axe on it, also with reduced motion and forced colours. It runs on the Vite dev
// server, because production builds leave the page out. No stack is needed.
//
// The screenshot baselines (design.spec.ts-snapshots/) are for Linux and the Chromium that this
// Playwright version installs. Another platform or browser build renders text differently: make
// its own baselines there with --update-snapshots, after looking at them.
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

const WCAG_TAGS = ["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"];

async function openDesignGuide(page: Page): Promise<void> {
  await page.goto("/_design");
  await expect(page.locator("main[data-design-guide]")).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
}

async function axeViolations(page: Page, disabledRules: string[] = []): Promise<string[]> {
  const results = await new AxeBuilder({ page }).withTags(WCAG_TAGS).disableRules(disabledRules).analyze();
  return results.violations.map(
    (violation) =>
      `${violation.id} (${violation.impact ?? "no impact"}): ${violation.nodes.map((node) => node.target.join(" ")).join(", ")}`,
  );
}

for (const { width, height } of [
  { width: 1440, height: 900 },
  { width: 390, height: 844 },
]) {
  test(`/_design matches its screenshot at ${String(width)} pixels wide`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await openDesignGuide(page);

    await expect(page).toHaveScreenshot(`design-${String(width)}.png`, { fullPage: true });
  });
}

test("axe finds no violations on /_design", async ({ page }) => {
  await openDesignGuide(page);

  expect(await axeViolations(page)).toEqual([]);
});

test.describe("with reduced motion and forced colours", () => {
  test.use({ reducedMotion: "reduce", forcedColors: "active" });

  test("axe finds no violations on /_design", async ({ page }) => {
    await openDesignGuide(page);
    expect(await page.evaluate(() => matchMedia("(forced-colors: active)").matches)).toBe(true);
    expect(await page.evaluate(() => matchMedia("(prefers-reduced-motion: reduce)").matches)).toBe(true);
    // The system palette replaces the theme: the title and the muted text both paint in CanvasText.
    const colours = await page.evaluate(() => {
      const probe = document.createElement("span");
      probe.style.color = "CanvasText";
      document.body.append(probe);
      const canvasText = getComputedStyle(probe).color;
      probe.remove();
      const colourOf = (selector: string) => {
        const element = document.querySelector(selector);
        return element === null ? "missing" : getComputedStyle(element).color;
      };
      return { canvasText, title: colourOf("main h1"), muted: colourOf("main h3") };
    });
    expect(colours).toEqual({ canvasText: colours.canvasText, title: colours.canvasText, muted: colours.canvasText });

    // With forced colours the user's palette sets the contrast, and axe cannot measure it here:
    // Chromium paints the forced colour but reports -webkit-text-fill-color, which axe reads first,
    // with the theme's colour, so axe pairs light theme text with the forced white background.
    // The contrast of the theme itself is checked by the test above.
    expect(await axeViolations(page, ["color-contrast"])).toEqual([]);
  });
});
