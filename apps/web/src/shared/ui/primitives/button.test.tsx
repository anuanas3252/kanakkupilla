import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { Button } from "./button";

describe("Button", () => {
  it("activates with Enter and Space and keeps a visible focus class", async () => {
    const user = userEvent.setup();
    const onClick = vi.fn();
    render(<Button onClick={onClick}>Record payment</Button>);
    const button = screen.getByRole("button", { name: "Record payment" });

    await user.tab();
    expect(button).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(onClick).toHaveBeenCalledTimes(1);
    await user.keyboard(" ");
    expect(onClick).toHaveBeenCalledTimes(2);

    // DS-07: the focus ring is 2 px with a 2 px offset and is never removed.
    expect(button).toHaveClass("focus-visible:outline-2", "focus-visible:outline-offset-2");
    expect(button.className).not.toMatch(/outline-none/u);
  });

  it("does nothing when disabled", async () => {
    const user = userEvent.setup();
    const onClick = vi.fn();
    render(
      <Button disabled onClick={onClick}>
        Record payment
      </Button>,
    );
    await user.click(screen.getByRole("button", { name: "Record payment" }));
    expect(onClick).not.toHaveBeenCalled();
  });

  it("styles each variant from tokens, and the link variant never uses ember", () => {
    const expected = {
      primary: "bg-primary",
      secondary: "bg-popover",
      ghost: "text-muted-foreground",
      destructive: "bg-ember",
      link: "underline",
    } as const;
    for (const [variant, token] of Object.entries(expected)) {
      const { unmount } = render(<Button variant={variant as keyof typeof expected}>{variant}</Button>);
      expect(screen.getByRole("button", { name: variant })).toHaveClass(token);
      unmount();
    }
    render(<Button variant="link">Read more</Button>);
    expect(screen.getByRole("button", { name: "Read more" }).className).not.toMatch(/ember/u);
  });

  it("sizes sm, md and lg to 32, 40 and 48 px, and grows to 44 px on a coarse pointer", () => {
    const expected = { sm: "h-8", md: "h-10", lg: "h-12" } as const;
    for (const [size, height] of Object.entries(expected)) {
      const { unmount } = render(<Button size={size as keyof typeof expected}>{size}</Button>);
      const button = screen.getByRole("button", { name: size });
      expect(button).toHaveClass(height, "pointer-coarse:min-h-11");
      unmount();
    }
  });

  it("defaults to the primary variant and the md size", () => {
    render(<Button>Save</Button>);
    expect(screen.getByRole("button", { name: "Save" })).toHaveClass("bg-primary", "h-10");
  });

  it("renders its child element with the button styles when asChild is set", () => {
    render(
      <Button asChild variant="secondary">
        <a href="/accounts">Accounts</a>
      </Button>,
    );
    const link = screen.getByRole("link", { name: "Accounts" });
    expect(link).toHaveAttribute("href", "/accounts");
    expect(link).toHaveClass("bg-popover");
  });

  it("is a plain button by default, so it does not submit the form it sits in", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    render(
      <form
        onSubmit={(event) => {
          event.preventDefault();
          onSubmit();
        }}
      >
        <Button>Show more</Button>
        <Button type="submit">Sign in</Button>
      </form>,
    );

    expect(screen.getByRole("button", { name: "Show more" })).toHaveAttribute("type", "button");
    await user.click(screen.getByRole("button", { name: "Show more" }));
    expect(onSubmit).not.toHaveBeenCalled();

    expect(screen.getByRole("button", { name: "Sign in" })).toHaveAttribute("type", "submit");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });

  it("keeps a reset type, and adds no type to the element it renders with asChild", () => {
    render(
      <>
        <Button type="reset">Clear</Button>
        <Button asChild>
          <a href="/accounts">Accounts</a>
        </Button>
      </>,
    );

    expect(screen.getByRole("button", { name: "Clear" })).toHaveAttribute("type", "reset");
    expect(screen.getByRole("link", { name: "Accounts" })).not.toHaveAttribute("type");
  });
});
