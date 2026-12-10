import { zodResolver } from "@hookform/resolvers/zod";
import { confirmTotpEnrolmentMutation, startTotpEnrolmentMutation } from "@kanakku/api-client";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { ApiProblem } from "@/shared/api";
import { Alert, Button, FormField, Input, toast } from "@/shared/ui";
import { failureMessage, isStepUpRequired } from "../failure";
import { type ConfirmCodeValues, confirmCodeSchema, toTotpCode } from "../forms";
import { refetchSessionList } from "../queries";
import { useSingleFlight } from "../useSingleFlight";
import { useStepUp } from "../useStepUp";
import { CopyButton } from "./CopyButton";
import { SettingsCard } from "./SettingsCard";
import { Time } from "./Time";

const START_LABEL = "Set up a new authenticator";

const NOTICES = {
  wrongCode: "That code did not match. Check the key in your app and try again.",
  gone: "This setup is no longer available. Start again.",
  expired: "This setup expired. Start again.",
} as const;

// A pending enrolment ends for good on these answers, so the secret goes and the owner starts again.
function endedNotice(error: unknown): string | null {
  if (!(error instanceof ApiProblem)) {
    return null;
  }
  if (error.status === 404) {
    return NOTICES.gone;
  }
  return error.status === 409 && error.code === "enrolment_expired" ? NOTICES.expired : null;
}

// Replacing the authenticator (ACC-02). The API makes a new secret and shows it once, in the answer
// of one POST, as text and as an `otpauth` URI. The owner adds it to an authenticator app and
// confirms with a code of the new secret, which replaces the old one and ends the other sessions.
// M0 shows no QR code and no `otpauth:` link: both are text. The secret lives in this panel's
// mutation result only (`gcTime: 0`), and "Cancel", a confirmed change, unmounting and signing out
// each let go of it. It never reaches a query, browser storage, a cookie, the URL or a log.
export function TotpEnrolmentPanel() {
  const queryClient = useQueryClient();
  const stepUp = useStepUp();
  const start = useMutation({ ...startTotpEnrolmentMutation(), gcTime: 0 });
  const confirm = useMutation({ ...confirmTotpEnrolmentMutation(), gcTime: 0 });
  const singleFlight = useSingleFlight();
  const [notice, setNotice] = useState<string | null>(null);
  const startButton = useRef<HTMLButtonElement>(null);
  const enrolment = start.data;
  const { register, handleSubmit, setValue, setFocus, reset, formState } = useForm<ConfirmCodeValues>({
    resolver: zodResolver(confirmCodeSchema),
    defaultValues: { totp_code: "" },
  });
  const { errors } = formState;

  // The owner's next step is the code field when the setup shows, and the start button after it
  // went away.
  const hasEnrolment = enrolment !== undefined;
  const wasShown = useRef(false);
  useEffect(() => {
    if (hasEnrolment) {
      setFocus("totp_code");
    } else if (wasShown.current) {
      startButton.current?.focus();
    }
    wasShown.current = hasEnrolment;
  }, [hasEnrolment, setFocus]);

  function leave() {
    start.reset();
    reset();
  }

  function begin(): Promise<void> {
    return singleFlight(async () => {
      setNotice(null);
      try {
        await stepUp.run(() => start.mutateAsync({}));
      } catch (error) {
        // The owner cancelled the step-up: nothing changed, and nothing is wrong.
        if (!isStepUpRequired(error)) {
          setNotice(failureMessage(error));
        }
      }
    });
  }

  function onConfirm(values: ConfirmCodeValues): Promise<void> {
    return singleFlight(async () => {
      if (enrolment === undefined) {
        return;
      }
      setNotice(null);
      try {
        await stepUp.run(() =>
          confirm.mutateAsync({
            path: { enrolment_id: enrolment.enrolment_id },
            body: { totp_code: toTotpCode(values.totp_code) },
          }),
        );
      } catch (error) {
        // The owner cancelled the step-up: the setup stays as it is.
        if (isStepUpRequired(error)) {
          return;
        }
        const ended = endedNotice(error);
        if (ended !== null) {
          setNotice(ended);
          leave();
          return;
        }
        // A wrong code is the generic 401 and the setup stays pending. The used code is no use
        // again, so the field is empty and the owner types the next one.
        setNotice(failureMessage(error, error instanceof ApiProblem && error.status === 401 ? NOTICES.wrongCode : undefined));
        setValue("totp_code", "");
        setFocus("totp_code");
        return;
      } finally {
        confirm.reset();
      }
      leave();
      toast.success("Authenticator replaced. Your other devices were signed out.");
      void refetchSessionList(queryClient);
    });
  }

  return (
    <SettingsCard
      title="Authenticator app"
      description="Replace the authenticator app you use to sign in. Your other devices are signed out when you confirm."
    >
      {notice !== null && <Alert tone="critical" title={notice} />}
      {enrolment === undefined ? (
        <div>
          <Button
            ref={startButton}
            variant="secondary"
            disabled={start.isPending}
            onClick={() => {
              void begin();
            }}
          >
            {START_LABEL}
          </Button>
        </div>
      ) : (
        <>
          <p className="max-w-[72ch] text-body text-muted-foreground">
            Add this key to your authenticator app, then enter the code it shows. The key is shown once. Your old
            authenticator keeps working until you confirm.
          </p>
          <dl className="flex flex-col gap-3">
            <div className="flex flex-col gap-1">
              <dt className="text-label text-muted-foreground">Secret key</dt>
              <dd className="flex flex-col items-start gap-2">
                <code className="rounded-md bg-popover px-3 py-2 font-mono text-body break-all text-foreground select-text">
                  {enrolment.secret}
                </code>
                <CopyButton label="Copy secret key" value={enrolment.secret} />
              </dd>
            </div>
            <div className="flex flex-col gap-1">
              <dt className="text-label text-muted-foreground">Setup link</dt>
              <dd className="flex flex-col items-start gap-2">
                <code className="rounded-md bg-popover px-3 py-2 font-mono text-body break-all text-foreground select-text">
                  {enrolment.provisioning_uri}
                </code>
                <CopyButton label="Copy setup link" value={enrolment.provisioning_uri} />
              </dd>
            </div>
          </dl>
          <p className="text-caption text-muted-foreground">
            This setup expires <Time value={enrolment.expires_at} />.
          </p>
          <form
            noValidate
            className="flex max-w-sm flex-col gap-4"
            onSubmit={(event) => {
              void handleSubmit(onConfirm)(event);
            }}
          >
            <FormField label="Code from your authenticator" error={errors.totp_code?.message}>
              <Input inputMode="numeric" autoComplete="one-time-code" {...register("totp_code")} />
            </FormField>
            <div className="flex flex-wrap gap-2">
              <Button type="submit" disabled={confirm.isPending}>
                Confirm new authenticator
              </Button>
              <Button
                variant="ghost"
                onClick={() => {
                  setNotice(null);
                  leave();
                }}
              >
                Cancel
              </Button>
            </div>
          </form>
        </>
      )}
    </SettingsCard>
  );
}
