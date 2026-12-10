import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FormField } from "./form-field";
import { Input } from "./input";

describe("FormField", () => {
  it("links error text through aria-describedby and sets aria-invalid", () => {
    render(
      <FormField label="Login" description="The login you chose at set-up." error="Enter your login.">
        <Input />
      </FormField>,
    );
    const input = screen.getByLabelText("Login");
    const error = screen.getByText("Enter your login.");

    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(error.id).not.toBe("");
    expect(input.getAttribute("aria-describedby")?.split(" ")).toContain(error.id);
    expect(input).toHaveAccessibleDescription("The login you chose at set-up. Enter your login.");
  });

  it("describes the control with the help text only when there is no error", () => {
    render(
      <FormField label="Login" description="The login you chose at set-up.">
        <Input />
      </FormField>,
    );
    const input = screen.getByLabelText("Login");
    expect(input).not.toHaveAttribute("aria-invalid");
    expect(input).toHaveAccessibleDescription("The login you chose at set-up.");
  });

  it("adds no description and no invalid flag to a plain field", () => {
    render(
      <FormField label="Login">
        <Input />
      </FormField>,
    );
    const input = screen.getByLabelText("Login");
    expect(input).not.toHaveAttribute("aria-invalid");
    expect(input).not.toHaveAttribute("aria-describedby");
  });

  it("keeps the id and the aria-describedby the caller put on the control", () => {
    render(
      <FormField label="Login" error="Enter your login.">
        <Input id="login-input" aria-describedby="caller-hint" />
      </FormField>,
    );
    const input = screen.getByLabelText("Login");
    expect(input).toHaveAttribute("id", "login-input");
    const ids = input.getAttribute("aria-describedby")?.split(" ") ?? [];
    expect(ids).toContain("caller-hint");
    expect(ids).toContain(screen.getByText("Enter your login.").id);
  });

  it("shows the error with an icon, and the control border turns ember through aria-invalid", () => {
    const { container } = render(
      <FormField label="Login" error="Enter your login.">
        <Input />
      </FormField>,
    );
    const error = screen.getByText("Enter your login.");
    expect(error.parentElement?.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
    expect(container.querySelector("input")).toHaveClass("aria-invalid:border-ember");
  });
});
