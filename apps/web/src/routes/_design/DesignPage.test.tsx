import { readFileSync } from "node:fs";
import path from "node:path";
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderInRouter } from "@/test/renderInRouter";
import { DesignPage } from "./DesignPage";

// Every colour token the app defines, read from the one file that defines colours (DS-02).
function themeTokens(): string[] {
  const css = readFileSync(path.join(import.meta.dirname, "../../shared/ui/theme.css"), "utf8");
  const root = /:root\s*\{([^}]*)\}/u.exec(css);
  if (root?.[1] === undefined) {
    throw new Error("theme.css has no :root block.");
  }
  return [...root[1].matchAll(/^\s*(--[a-z0-9-]+)\s*:/gmu)].map((match) => match[1] ?? "");
}

const STATUSES = ["critical", "attention", "positive", "info", "pending", "stale", "incomplete"];

describe("DesignPage", () => {
  it("carries data-design-guide on its root element", async () => {
    const { container } = await renderInRouter(<DesignPage />);
    expect(container.querySelector("[data-design-guide]")).not.toBeNull();
    expect(screen.getByRole("main")).toHaveAttribute("data-design-guide");
    expect(screen.getByRole("heading", { level: 1, name: "Style guide" })).toBeVisible();
  });

  it("shows every token in theme.css as a swatch that reads its variable", async () => {
    const { container } = await renderInRouter(<DesignPage />);
    const tokens = themeTokens();
    expect(tokens.length).toBeGreaterThan(40);
    for (const token of tokens) {
      const swatch = container.querySelector<HTMLElement>(`[data-token="${token}"]`);
      expect(swatch, `a swatch for ${token}`).not.toBeNull();
      expect(swatch?.style.backgroundColor).toBe(`var(${token})`);
    }
  });

  it("shows every shared component", async () => {
    const { container } = await renderInRouter(<DesignPage />);
    for (const name of [
      "Button",
      "Input and FormField",
      "Dialog",
      "Toaster",
      "StatusBadge",
      "Alert",
      "EmptyState",
      "ErrorState",
      "Sidebar",
      "BottomTabs",
      "PageHeader",
    ]) {
      expect(screen.getByRole("heading", { level: 2, name }), `a section for ${name}`).toBeVisible();
    }

    const shownStatuses = [...container.querySelectorAll("[data-status]")].map((el) => el.getAttribute("data-status"));
    for (const status of STATUSES) {
      expect(shownStatuses).toContain(status);
    }
    // Five variants at three sizes.
    expect(container.querySelectorAll("[data-variant]").length).toBeGreaterThanOrEqual(15);
  });

  it("mounts no Toaster of its own, because the providers mount the one Toaster", async () => {
    await renderInRouter(<DesignPage />);

    expect(screen.getByRole("heading", { level: 2, name: "Toaster" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Show success toast" })).toBeVisible();
    expect(document.querySelectorAll('section[aria-label^="Notifications"]')).toHaveLength(0);
  });
});
