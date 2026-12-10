import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Alert } from "./Alert";

describe("Alert", () => {
  it("shows the icon, the title and the body for every tone", () => {
    for (const tone of ["critical", "attention", "positive", "info"] as const) {
      const { container, unmount } = render(
        <Alert tone={tone} title={`Title ${tone}`}>
          Body {tone}
        </Alert>,
      );
      expect(screen.getByText(`Title ${tone}`)).toBeVisible();
      expect(screen.getByText(`Body ${tone}`)).toBeVisible();
      expect(container.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
      unmount();
    }
  });

  it("announces critical and attention alerts assertively and the others politely", () => {
    const { rerender } = render(<Alert tone="critical" title="Sign-in failed" />);
    expect(screen.getByRole("alert")).toHaveTextContent("Sign-in failed");

    rerender(<Alert tone="attention" title="Check the date" />);
    expect(screen.getByRole("alert")).toHaveTextContent("Check the date");

    rerender(<Alert tone="positive" title="Password changed" />);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent("Password changed");

    rerender(<Alert tone="info" title="Draft saved" />);
    expect(screen.getByRole("status")).toHaveTextContent("Draft saved");
  });
});
