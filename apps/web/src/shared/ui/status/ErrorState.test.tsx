import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ErrorState } from "./ErrorState";

describe("ErrorState", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows the correlation id with a copy button", async () => {
    const user = userEvent.setup();
    render(
      <ErrorState
        title="Accounts did not load"
        nextStep="Try again in a minute. If it keeps failing, give support this reference."
        correlationId="01JABCDEF"
      />,
    );

    expect(screen.getByRole("alert")).toBeVisible();
    expect(screen.getByRole("heading", { name: "Accounts did not load" })).toBeVisible();
    expect(screen.getByText(/Try again in a minute/u)).toBeVisible();
    expect(screen.getByText("01JABCDEF")).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Copy correlation ID" }));

    await expect(navigator.clipboard.readText()).resolves.toBe("01JABCDEF");
    expect(screen.getByRole("status")).toHaveTextContent("Correlation ID copied");
  });

  it("says so when the browser refuses the copy, and leaves the id on screen to copy by hand", async () => {
    const user = userEvent.setup();
    vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("denied"));
    render(<ErrorState title="Accounts did not load" nextStep="Try again." correlationId="01JABCDEF" />);

    await user.click(screen.getByRole("button", { name: "Copy correlation ID" }));

    expect(await screen.findByText(/Could not copy/u)).toBeInTheDocument();
    expect(screen.getByText("01JABCDEF")).toBeVisible();
  });

  it("shows no copy button when the error has no correlation id", () => {
    render(<ErrorState title="Page not found" nextStep="Check the address, or go back to Today." />);
    expect(screen.queryByRole("button", { name: /copy/iu })).toBeNull();
    expect(screen.queryByText(/correlation id/iu)).toBeNull();
  });

  it("marks the icon decorative", () => {
    const { container } = render(<ErrorState title="Accounts did not load" nextStep="Try again." />);
    expect(container.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  });
});
