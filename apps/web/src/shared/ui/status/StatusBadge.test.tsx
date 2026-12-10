import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { StatusBadge } from "./StatusBadge";

// DESIGN 5.3: each status has one fixed lucide icon.
const EXPECTED_ICON = {
  critical: "lucide-octagon-alert",
  attention: "lucide-triangle-alert",
  positive: "lucide-circle-check",
  info: "lucide-info",
  pending: "lucide-loader-circle",
  stale: "lucide-clock",
  incomplete: "lucide-circle-dashed",
} as const;

const STATUSES = Object.keys(EXPECTED_ICON) as (keyof typeof EXPECTED_ICON)[];

describe("StatusBadge", () => {
  it("renders icon and label for every status", () => {
    for (const status of STATUSES) {
      const label = `Label for ${status}`;
      const { container, unmount } = render(<StatusBadge status={status} label={label} />);

      expect(screen.getByText(label)).toBeVisible();
      const icon = container.querySelector("svg");
      expect(icon, `${status} has an icon`).not.toBeNull();
      expect(icon).toHaveClass(EXPECTED_ICON[status]);
      expect(icon).toHaveAttribute("aria-hidden", "true");
      unmount();
    }
  });

  it("uses a different icon for statuses that share a colour treatment", () => {
    const pairs = [
      ["critical", "incomplete"],
      ["attention", "stale"],
      ["info", "pending"],
    ] as const;
    for (const [first, second] of pairs) {
      expect(EXPECTED_ICON[first]).not.toBe(EXPECTED_ICON[second]);
    }
  });

  it("marks the status on the element and keeps the label as the accessible text", () => {
    render(<StatusBadge status="stale" label="Rate from 3 Dec" />);
    const badge = screen.getByText("Rate from 3 Dec").closest("[data-status]");
    expect(badge).toHaveAttribute("data-status", "stale");
    expect(badge).toHaveTextContent("Rate from 3 Dec");
  });

  it("spins the pending icon only when motion is allowed", () => {
    const { container } = render(<StatusBadge status="pending" label="Processing" />);
    expect(container.querySelector("svg")).toHaveClass("motion-safe:animate-spin");
  });
});
