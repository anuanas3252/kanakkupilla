import { zodResolver } from "@hookform/resolvers/zod";
import { changePasswordMutation } from "@kanakku/api-client";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { ApiProblem, applyProblemToForm } from "@/shared/api";
import { Alert, Button, FormField, Input, toast } from "@/shared/ui";
import { failureMessage, GENERIC_FAILURE, isStepUpRequired } from "../failure";
import { changePasswordSchema, type ChangePasswordValues } from "../forms";
import { refetchSessionList } from "../queries";
import { useSingleFlight } from "../useSingleFlight";
import { useStepUp } from "../useStepUp";
import { SettingsCard } from "./SettingsCard";

// Changing the password (SEC-05). The step-up proved the current password, so the form asks only
// for the new one, twice. The password goes in the body of one POST. The form never trims or
// changes it, never stores it, and forgets it when the change worked. The API signs out every
// other session, and this one goes on.
export function ChangePasswordForm() {
  const queryClient = useQueryClient();
  const stepUp = useStepUp();
  // The request holds the new password, so the mutation is dropped as soon as it is done.
  const change = useMutation({ ...changePasswordMutation(), gcTime: 0 });
  const singleFlight = useSingleFlight();
  const [failure, setFailure] = useState<string | null>(null);
  const { register, handleSubmit, setError, reset, formState } = useForm<ChangePasswordValues>({
    resolver: zodResolver(changePasswordSchema),
    defaultValues: { new_password: "", confirm_password: "" },
  });
  const { errors } = formState;

  function onSubmit(values: ChangePasswordValues): Promise<void> {
    return singleFlight(async () => {
      setFailure(null);
      try {
        await stepUp.run(() => change.mutateAsync({ body: { new_password: values.new_password } }));
      } catch (error) {
        // The owner cancelled the step-up: nothing changed, and nothing is wrong.
        if (isStepUpRequired(error)) {
          return;
        }
        if (error instanceof ApiProblem && error.status === 422 && applyProblemToForm(error, setError, ["new_password"])) {
          return;
        }
        setFailure(failureMessage(error, GENERIC_FAILURE));
        return;
      } finally {
        change.reset();
      }
      reset();
      toast.success("Password changed. Your other devices were signed out.");
      void refetchSessionList(queryClient);
    });
  }

  return (
    <SettingsCard title="Password" description="Changing your password signs out every other device.">
      <form
        noValidate
        className="flex max-w-sm flex-col gap-4"
        onSubmit={(event) => {
          void handleSubmit(onSubmit)(event);
        }}
      >
        {failure !== null && <Alert tone="critical" title={failure} />}
        <FormField label="New password" description="Use 12 to 1,024 characters." error={errors.new_password?.message}>
          <Input type="password" autoComplete="new-password" {...register("new_password")} />
        </FormField>
        <FormField label="Confirm new password" error={errors.confirm_password?.message}>
          <Input type="password" autoComplete="new-password" {...register("confirm_password")} />
        </FormField>
        <div>
          <Button type="submit" disabled={change.isPending}>
            Change password
          </Button>
        </div>
      </form>
    </SettingsCard>
  );
}
