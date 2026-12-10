import { createRoute, Link } from "@tanstack/react-router";
import { Sun } from "lucide-react";
import { Button, EmptyState, PageHeader } from "@/shared/ui";
import { authenticatedRoute } from "../_authenticated";

// The Today page is a placeholder in M0: nothing to show yet, and one way forward.
function TodayPage() {
  return (
    <>
      <PageHeader title="Today" />
      <EmptyState
        icon={Sun}
        message="Nothing to show yet. Start by checking how you sign in."
        action={
          <Button asChild variant="secondary">
            <Link to="/settings/security">Open security settings</Link>
          </Button>
        }
      />
    </>
  );
}

export const todayRoute = createRoute({
  getParentRoute: () => authenticatedRoute,
  path: "/",
  component: TodayPage,
});
