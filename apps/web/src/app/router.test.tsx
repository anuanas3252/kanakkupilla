import { Link } from "@tanstack/react-router";
import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { App } from "./App";
import { router } from "./router";

it("serves the style guide at /_design in a development build", async () => {
  // Vitest runs with import.meta.env.DEV set, like `vite dev`. A production build drops the
  // route and its chunk, which the build check in the task plan confirms.
  expect(import.meta.env.DEV).toBe(true);
  router.history.push("/_design");

  const { container } = render(<App />);

  expect(await screen.findByRole("heading", { level: 1, name: "Style guide" })).toBeVisible();
  expect(container.querySelector("[data-design-guide]")).not.toBeNull();
});

// A type test: `tsc` (make typecheck) fails when the registered router stops knowing its paths,
// for example when the route list is typed as AnyRoute[]. It never runs.
export function TypedLinks() {
  return (
    <>
      <Link to="/_design">Style guide</Link>
      <Link to="/">Today</Link>
      <Link to="/settings/security">Security</Link>
      <Link to="/sign-in">Sign in</Link>
      <Link to="/sign-in" search={{ redirect: "/accounts" }}>
        Sign in, then accounts
      </Link>
      {/* @ts-expect-error The redirect of the sign-in page is a string. */}
      <Link to="/sign-in" search={{ redirect: 42 }}>
        Sign in, then nowhere
      </Link>
      {/* @ts-expect-error "/no-such-route" is not a route of the registered router. */}
      <Link to="/no-such-route">Nowhere</Link>
    </>
  );
}

it("keeps typed routes", () => {
  expect(TypedLinks).toBeTypeOf("function");
});
