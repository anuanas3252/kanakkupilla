import { zodResolver } from "@hookform/resolvers/zod";
import { signInMutation } from "@kanakku/api-client";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { ApiProblem, sessionQueryOptions } from "@/shared/api";
import { safeRedirect } from "@/shared/navigation/safeRedirect";
import { useSessionStore } from "@/shared/stores/session";
import { Alert, Button, FormField, Input } from "@/shared/ui";
import { applySignInProblem, SIGN_IN_MODES, type SignInMode, signInSchema, type SignInValues, toSignInRequest } from "../forms";

// What the form tells the owner about the last attempt. The copy is fixed. Nothing of the
// server's error text reaches the page, so a response cannot put its own words there.
type Notice =
  | { kind: "failed" }
  // `seconds` is the wait the API asked for. It is missing when the API gave none or gave a value
  // that is not a whole, positive number of seconds.
  | { kind: "throttled"; seconds: number | undefined }
  | { kind: "error" };

const MODE_LABELS: Record<SignInMode, string> = {
  totp: "Authenticator code",
  recovery: "Recovery code",
};

function secondsText(count: number): string {
  return `${String(count)} ${count === 1 ? "second" : "seconds"}`;
}

function waitSeconds(retryAfterSeconds: number | undefined): number | undefined {
  return retryAfterSeconds !== undefined && retryAfterSeconds >= 1 ? retryAfterSeconds : undefined;
}

function NoticeAlert({ notice }: { notice: Notice }) {
  switch (notice.kind) {
    case "failed":
      return <Alert tone="critical" title="Sign-in failed. Check your details and try again." />;
    case "throttled":
      return (
        <Alert
          tone="attention"
          title={
            notice.seconds === undefined
              ? "Too many attempts. Try again later."
              : `Too many attempts. Try again in ${secondsText(notice.seconds)}.`
          }
        />
      );
    case "error":
      return <Alert tone="critical" title="Something went wrong. Try again." />;
  }
}

export interface SignInFormProps {
  // The `redirect` parameter of the sign-in URL, as it came. It is untrusted, and it is read
  // through safeRedirect only when the sign-in succeeded.
  redirect?: string;
}

// The sign-in form: the login, the password, and a second factor, which is an authenticator code
// or a recovery code. The credentials go only in the body of one POST. Nothing is stored: the
// CSRF token of the new session goes to the in-memory session store (SR-22, SR-23, FRE-06), and
// nothing is shown as signed in before the API says so (FRE-07).
export function SignInForm({ redirect }: SignInFormProps) {
  const router = useRouter();
  const queryClient = useQueryClient();
  // The request holds the login, the password and the code, so the mutation is dropped as soon as it is done.
  const signIn = useMutation({ ...signInMutation(), gcTime: 0 });
  const [notice, setNotice] = useState<Notice | null>(null);
  const { register, handleSubmit, control, setValue, setError, setFocus, getValues, getFieldState, formState } =
    useForm<SignInValues>({
      resolver: zodResolver(signInSchema),
      defaultValues: { login: "", password: "", mode: "totp", totp_code: "", recovery_code: "" },
    });
  const mode = useWatch({ control, name: "mode" });
  const { errors } = formState;

  // After a 429 the API refuses every attempt until the wait is over, and each refused attempt
  // only adds noise. The button stays off for that long. With no usable wait it stays on.
  const throttledFor = notice?.kind === "throttled" ? notice.seconds : undefined;
  const locked = throttledFor !== undefined;
  useEffect(() => {
    if (throttledFor === undefined) {
      return;
    }
    const timer = setTimeout(() => {
      setNotice(null);
    }, throttledFor * 1000);
    return () => {
      clearTimeout(timer);
    };
  }, [notice, throttledFor]);

  function chooseMode(next: SignInMode) {
    setValue("mode", next);
  }

  // A used or wrong code is no use again, so both codes go. The login and the password stay,
  // because the owner cannot tell which of them was wrong. Focus goes to the first empty field.
  function startOver(selected: SignInMode) {
    setValue("totp_code", "");
    setValue("recovery_code", "");
    const code = selected === "totp" ? "totp_code" : "recovery_code";
    const firstEmpty = (["login", "password", code] as const).find((name) => getValues(name) === "");
    if (firstEmpty !== undefined) {
      setFocus(firstEmpty);
    }
  }

  function showFieldErrors(selected: SignInMode) {
    const code = selected === "totp" ? "totp_code" : "recovery_code";
    const first = (["login", "password", code] as const).find((name) => getFieldState(name).error !== undefined);
    if (first !== undefined) {
      setFocus(first);
    }
  }

  function fail(error: unknown, selected: SignInMode) {
    if (error instanceof ApiProblem) {
      if (error.status === 401) {
        setNotice({ kind: "failed" });
        startOver(selected);
        return;
      }
      if (error.status === 429) {
        setNotice({ kind: "throttled", seconds: waitSeconds(error.retryAfterSeconds) });
        return;
      }
      if (error.status === 422 && applySignInProblem(error, setError, selected)) {
        showFieldErrors(selected);
        return;
      }
    }
    setNotice({ kind: "error" });
  }

  async function onSubmit(values: SignInValues) {
    if (signIn.isPending || locked) {
      return;
    }
    setNotice(null);
    let session;
    try {
      session = await signIn.mutateAsync({ body: toSignInRequest(values) });
    } catch (error) {
      fail(error, values.mode);
      return;
    } finally {
      signIn.reset();
    }
    // The cookie is set by the response. The body carries the CSRF token, which the page keeps in
    // memory for the commands that follow. The session query starts with the session the API just
    // returned, so the next page does not ask for it again.
    useSessionStore.getState().setCsrfToken(session.csrf_token);
    queryClient.setQueryData(sessionQueryOptions().queryKey, session);
    router.history.replace(safeRedirect(redirect));
  }

  return (
    // method="post" so that a browser which submitted the form natively, for example before the
    // script ran, would never put the password in the URL. novalidate: the form shows its own
    // field errors (UX-05).
    <form
      aria-label="Sign in"
      method="post"
      noValidate
      className="flex flex-col gap-4"
      onSubmit={(event) => {
        void handleSubmit(onSubmit)(event);
      }}
    >
      {notice !== null && <NoticeAlert notice={notice} />}
      <FormField label="Login" error={errors.login?.message}>
        <Input
          type="text"
          autoComplete="username"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          {...register("login")}
        />
      </FormField>
      <FormField label="Password" error={errors.password?.message}>
        <Input type="password" autoComplete="current-password" {...register("password")} />
      </FormField>
      <div role="group" aria-label="Second factor" className="flex gap-2">
        {SIGN_IN_MODES.map((option) => (
          <Button
            key={option}
            type="button"
            size="sm"
            variant={option === mode ? "secondary" : "ghost"}
            aria-pressed={option === mode}
            onClick={() => {
              chooseMode(option);
            }}
          >
            {MODE_LABELS[option]}
          </Button>
        ))}
      </div>
      {mode === "totp" ? (
        <FormField label={MODE_LABELS.totp} error={errors.totp_code?.message}>
          <Input inputMode="numeric" autoComplete="one-time-code" {...register("totp_code")} />
        </FormField>
      ) : (
        <FormField label={MODE_LABELS.recovery} error={errors.recovery_code?.message}>
          <Input
            type="text"
            autoComplete="off"
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            {...register("recovery_code")}
          />
        </FormField>
      )}
      <Button type="submit" size="lg" className="w-full" disabled={signIn.isPending || locked}>
        Sign in
      </Button>
    </form>
  );
}
