import { regenerateRecoveryCodesMutation } from "@kanakku/api-client";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Alert, Button } from "@/shared/ui";
import { failureMessage, isStepUpRequired } from "../failure";
import { refetchSessionList } from "../queries";
import { useSingleFlight } from "../useSingleFlight";
import { useStepUp } from "../useStepUp";
import { CopyButton } from "./CopyButton";
import { SettingsCard } from "./SettingsCard";

// Recovery codes (ACC-02). New codes replace the old ones and end the other sessions. The 10 codes
// come back once, in the answer of one POST, and the API keeps only their hashes. They live in this
// panel's mutation result, and nowhere else: not in the query cache, browser storage, a cookie, the
// URL, the history state, or a log. `gcTime: 0` drops the mutation as soon as the panel lets go of
// it, and "Done", unmounting and signing out each let go. They render as text.
export function RecoveryCodesPanel() {
  const queryClient = useQueryClient();
  const stepUp = useStepUp();
  const regenerate = useMutation({ ...regenerateRecoveryCodesMutation(), gcTime: 0 });
  const singleFlight = useSingleFlight();
  const [failure, setFailure] = useState<string | null>(null);
  const list = useRef<HTMLUListElement>(null);
  const codes = regenerate.data?.codes;

  // The button that started the request is gone once the codes show, so focus goes to the codes.
  const hasCodes = codes !== undefined;
  useEffect(() => {
    if (hasCodes) {
      list.current?.focus();
    }
  }, [hasCodes]);

  function makeNewCodes(): Promise<void> {
    return singleFlight(async () => {
      setFailure(null);
      try {
        await stepUp.run(() => regenerate.mutateAsync({}));
      } catch (error) {
        // The owner cancelled the step-up: nothing changed, and nothing is wrong.
        if (!isStepUpRequired(error)) {
          setFailure(failureMessage(error));
        }
        return;
      }
      void refetchSessionList(queryClient);
    });
  }

  return (
    <SettingsCard
      title="Recovery codes"
      description="Use a recovery code to sign in if you lose your authenticator app. Each code works once. New codes replace the old ones and sign out your other devices."
    >
      {failure !== null && <Alert tone="critical" title={failure} />}
      {codes === undefined ? (
        <div>
          <Button
            variant="secondary"
            disabled={regenerate.isPending}
            onClick={() => {
              void makeNewCodes();
            }}
          >
            Make new recovery codes
          </Button>
        </div>
      ) : (
        <>
          <Alert tone="attention" title="Save these codes now">
            They are shown once. Store them somewhere safe. When you are done, they are hidden and cannot be shown
            again.
          </Alert>
          <ul
            ref={list}
            tabIndex={-1}
            aria-label="Recovery codes"
            className="grid gap-2 font-mono text-body text-foreground select-text sm:grid-cols-2"
          >
            {codes.map((code) => (
              <li key={code} className="rounded-md bg-popover px-3 py-2">
                {code}
              </li>
            ))}
          </ul>
          <div className="flex flex-wrap items-center gap-3">
            <CopyButton label="Copy codes" value={codes.join("\n")} />
            <Button
              onClick={() => {
                regenerate.reset();
              }}
            >
              Done
            </Button>
          </div>
        </>
      )}
    </SettingsCard>
  );
}
