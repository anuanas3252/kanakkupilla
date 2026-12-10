import { createRoute } from "@tanstack/react-router";
import type { ReactElement } from "react";
import { z } from "zod";
import { SignInForm } from "@/features/auth/components/SignInForm";
import { rootRoute } from "../root";

// The search of the sign-in page. `redirect` is where the owner was going. The raw string is kept,
// because the URL is input from outside and nothing is trusted at parse time. The sign-in form
// reads it through safeRedirect when the sign-in succeeded. A value that is not a string, such as
// ?redirect=42 or a repeated parameter, is dropped, so a bad URL still shows the page.
export const signInSearchSchema = z.object({
  redirect: z.string().optional().catch(undefined),
});

function SignInPage(): ReactElement {
  const { redirect } = signInRoute.useSearch();
  return (
    <main className="mx-auto flex min-h-dvh w-full max-w-sm flex-col justify-center gap-6 px-4 py-8">
      <header className="flex flex-col gap-1">
        <h1 className="text-title text-foreground">Sign in</h1>
        <p className="text-body text-muted-foreground">
          Use your login, your password, and a code from your authenticator app.
        </p>
      </header>
      <SignInForm redirect={redirect} />
    </main>
  );
}

// A public route (SR-03): the one page that needs no session. Every other route is behind the
// session check of the authenticated layout (T28).
export const signInRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/sign-in",
  validateSearch: signInSearchSchema,
  component: SignInPage,
});
