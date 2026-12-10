import { stepUpMutation } from "@kanakku/api-client";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { ApiProblem } from "@/shared/api";
import {
  Alert,
  Button,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  FormField,
  Input,
} from "@/shared/ui";
import { failureMessage } from "../failure";
import { stepUpSchema, type StepUpValues, toTotpCode } from "../forms";
import { invalidateSession } from "../queries";
import { useSingleFlight } from "../useSingleFlight";

const WRONG_DETAILS = "That did not work. Check your password and use a new code, then try again.";

export interface StepUpDialogProps {
  open: boolean;
  // The step-up worked: the session may now do what needs it, for 5 minutes.
  onSuccess: () => void;
  // The owner closed the dialog without a step-up.
  onCancel: () => void;
  // The control that started the action. Focus goes back to it when the dialog closes.
  returnFocusTo?: HTMLElement | null;
}

function StepUpForm({ onSuccess, onCancel }: Pick<StepUpDialogProps, "onSuccess" | "onCancel">) {
  const queryClient = useQueryClient();
  // The request holds the password, so the mutation is dropped as soon as it is done.
  const stepUp = useMutation({ ...stepUpMutation(), gcTime: 0 });
  const singleFlight = useSingleFlight();
  const [notice, setNotice] = useState<string | null>(null);
  const { register, handleSubmit, setValue, setFocus, formState } = useForm<StepUpValues>({
    resolver: zodResolver(stepUpSchema),
    defaultValues: { password: "", totp_code: "" },
  });
  const { errors } = formState;

  // The owner may close the dialog while the request is out. Its answer then changes nothing.
  const active = useRef(true);
  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
    };
  }, []);

  function onSubmit(values: StepUpValues): Promise<void> {
    return singleFlight(async () => {
      setNotice(null);
      try {
        await stepUp.mutateAsync({ body: { password: values.password, totp_code: toTotpCode(values.totp_code) } });
      } catch (error) {
        if (!active.current) {
          return;
        }
        // A used code is no use again, so the field is empty and the owner types the next one.
        setNotice(failureMessage(error, error instanceof ApiProblem && error.status === 401 ? WRONG_DETAILS : undefined));
        setValue("totp_code", "");
        setFocus("totp_code");
        return;
      } finally {
        stepUp.reset();
      }
      if (active.current) {
        void invalidateSession(queryClient);
        onSuccess();
      }
    });
  }

  return (
    <>
      <DialogHeader>
        <DialogTitle>Confirm it is you</DialogTitle>
        <DialogDescription>
          Enter your password and a new code from your authenticator app. Do not use the code you signed in with. Wait
          for the next one.
        </DialogDescription>
      </DialogHeader>
      <form
        noValidate
        className="flex flex-col gap-4"
        onSubmit={(event) => {
          void handleSubmit(onSubmit)(event);
        }}
      >
        {notice !== null && <Alert tone="critical" title={notice} />}
        <FormField label="Password" error={errors.password?.message}>
          <Input type="password" autoComplete="current-password" {...register("password")} />
        </FormField>
        <FormField label="Authenticator code" error={errors.totp_code?.message}>
          <Input inputMode="numeric" autoComplete="one-time-code" {...register("totp_code")} />
        </FormField>
        <DialogFooter>
          <Button variant="ghost" onClick={onCancel}>
            Cancel
          </Button>
          <Button type="submit" disabled={stepUp.isPending}>
            Confirm
          </Button>
        </DialogFooter>
      </form>
    </>
  );
}

// The step-up dialog (SR-32): the password and a new authenticator code, to open a 5 minute window
// for the credential changes. It is modal, so Radix traps focus and Escape closes it. The form
// lives inside the content, so closing the dialog forgets what was typed.
export function StepUpDialog({ open, onSuccess, onCancel, returnFocusTo }: StepUpDialogProps) {
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) {
          onCancel();
        }
      }}
    >
      <DialogContent
        onCloseAutoFocus={(event) => {
          // The control that started the action gets focus back, even when its state changed on the way.
          if (returnFocusTo?.isConnected === true) {
            event.preventDefault();
            returnFocusTo.focus();
          }
        }}
      >
        <StepUpForm onSuccess={onSuccess} onCancel={onCancel} />
      </DialogContent>
    </Dialog>
  );
}
