import { signOutMutation } from "@kanakku/api-client";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { broadcastSignedOut, signOutLocally } from "@/shared/session/signOut";
import { Button } from "@/shared/ui";
import { useSingleFlight } from "../useSingleFlight";

// Signs the owner out: it asks the API to end the session, then forgets everything this tab holds,
// tells the other tabs, and goes to sign-in. It signs out here even when the request fails (the
// session may be gone already, the API may be in maintenance or out of reach), because an owner
// who chose to sign out must never stay on a page of the session.
export function SignOutButton() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const signOut = useMutation(signOutMutation());
  const singleFlight = useSingleFlight();

  function onClick(): Promise<void> {
    return singleFlight(async () => {
      try {
        await signOut.mutateAsync({});
      } catch {
        // Nothing to tell the owner: the tab signs out below, whatever the API said.
      }
      try {
        signOutLocally(queryClient);
      } catch (error) {
        // A stream or store failed to let go. It is a bug to report, and the sign-out goes on.
        reportError(error);
      }
      broadcastSignedOut();
      await navigate({ to: "/sign-in" });
    });
  }

  return (
    <Button
      variant="secondary"
      disabled={signOut.isPending}
      onClick={() => {
        void onClick();
      }}
    >
      Sign out
    </Button>
  );
}
