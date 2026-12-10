import { revokeAllSessionsMutation } from "@kanakku/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Alert, Button, StatusBadge, toast } from "@/shared/ui";
import { failureMessage } from "../failure";
import { refetchSessionList, sessionsQueryOptions } from "../queries";
import { useSingleFlight } from "../useSingleFlight";
import { SettingsCard } from "./SettingsCard";
import { Time } from "./Time";

// The device classes the API reports. A class it does not report is shown as it came, as text.
const DEVICE_LABELS: Record<string, string> = {
  desktop: "Computer",
  mobile: "Phone or tablet",
  other: "Other device",
};

function deviceLabel(userAgentClass: string): string {
  return DEVICE_LABELS[userAgentClass] ?? userAgentClass;
}

// The owner's live sessions (ACC-03), with the one that sent this request marked "This device",
// and a button that signs out every other one. The list changes only after the API says so:
// the button asks, then the list is read again (FRE-07). Everything from the API is text.
export function SessionsTable() {
  const queryClient = useQueryClient();
  const sessions = useQuery(sessionsQueryOptions());
  const revoke = useMutation(revokeAllSessionsMutation());
  const singleFlight = useSingleFlight();
  const [failure, setFailure] = useState<string | null>(null);

  function signOutOthers(): Promise<void> {
    return singleFlight(async () => {
      setFailure(null);
      try {
        await revoke.mutateAsync({ body: { keep_current: true } });
      } catch (error) {
        setFailure(failureMessage(error));
        return;
      }
      // The list is read again, and the table shows what the API now holds.
      await refetchSessionList(queryClient);
      toast.success("Other devices were signed out.");
    });
  }

  const items = sessions.data?.items;
  const hasOthers = items?.some((item) => !item.current) === true;

  return (
    <SettingsCard title="Sessions" description="Devices that are signed in to your account.">
      {sessions.isPending && (
        <p role="status" className="text-body text-muted-foreground">
          Loading your sessions.
        </p>
      )}
      {sessions.isError && (
        <Alert tone="critical" title="Could not load your sessions. Reload the page to try again." />
      )}
      {items !== undefined && (
        <div className="overflow-x-auto">
          <table aria-label="Signed-in devices" className="w-full text-left text-body">
            <thead>
              <tr className="border-b border-border text-label text-muted-foreground">
                <th scope="col" className="py-2 pr-4 font-medium">
                  Device
                </th>
                <th scope="col" className="py-2 pr-4 font-medium">
                  Signed in
                </th>
                <th scope="col" className="py-2 font-medium">
                  Last active
                </th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={item.session_id} className="border-b border-border last:border-b-0">
                  <td className="py-3 pr-4">
                    <span className="flex flex-wrap items-center gap-2">
                      <span>{deviceLabel(item.user_agent_class)}</span>
                      {item.current && <StatusBadge status="positive" label="This device" />}
                    </span>
                  </td>
                  <td className="py-3 pr-4 text-muted-foreground">
                    <Time value={item.created_at} />
                  </td>
                  <td className="py-3 text-muted-foreground">
                    <Time value={item.last_seen_at} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {failure !== null && <Alert tone="critical" title={failure} />}
      <div>
        <Button
          variant="secondary"
          disabled={!hasOthers || revoke.isPending}
          onClick={() => {
            void signOutOthers();
          }}
        >
          Sign out other devices
        </Button>
      </div>
    </SettingsCard>
  );
}
