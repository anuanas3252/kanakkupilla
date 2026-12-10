import { render, screen } from "@testing-library/react";
import { Inbox } from "lucide-react";
import { describe, expect, it } from "vitest";
import { Button } from "../primitives/button";
import { EmptyState } from "./EmptyState";

describe("EmptyState", () => {
  it("shows an icon, one sentence and one action", () => {
    const { container } = render(
      <EmptyState icon={Inbox} message="No accounts yet." action={<Button>Add an account</Button>} />,
    );
    expect(screen.getByText("No accounts yet.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Add an account" })).toBeVisible();
    expect(container.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  });
});
