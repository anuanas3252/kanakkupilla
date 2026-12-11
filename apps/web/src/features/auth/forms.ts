import type { SignInRequest } from "@kanakku/api-client";
import type { UseFormSetError } from "react-hook-form";
import { z } from "zod";
import { ApiProblem, applyProblemToForm } from "@/shared/api";
import { passwordLength } from "@/shared/lib/passwordLength";

export const SIGN_IN_MODES = ["totp", "recovery"] as const;
export type SignInMode = (typeof SIGN_IN_MODES)[number];

// The limits of the form. The login and the password are the API's, and the recovery code is the
// longest the API takes (32 characters). The sign-in form checks the password for length only: a
// weak password is the API's to refuse, and the form never trims or changes it. The password
// length is counted as the API counts it (passwordLength).
const MAX_LOGIN = 128;
const MAX_PASSWORD = 1024;
const MAX_RECOVERY_INPUT = 32;
const RECOVERY_CODE_LENGTH = 12;

// ASCII digits only. In JavaScript `\d` never matches another script's digits.
const TOTP_PATTERN = /^\d{6}$/u;

// A pasted recovery code may carry spaces and hyphens. The API drops them, so the form counts
// without them. An authenticator app shows its code as "123 456".
const SEPARATORS = /[\s-]+/gu;
const WHITESPACE = /\s+/gu;

// The code of the API's error for a body with no code or with two. It is an error of the whole
// body, so its loc names no field.
const EXACTLY_ONE_CODE = "exactly_one_code";

const MESSAGES = {
  login: "Enter your login.",
  loginLong: `Use at most ${String(MAX_LOGIN)} characters.`,
  password: "Enter your password.",
  passwordLong: "Use at most 1,024 characters.",
  totp: "Enter the 6 digits from your authenticator app.",
  recovery: "Enter your recovery code, like abcd-efgh-ijkl.",
  exactlyOneCode: {
    totp: "Enter the 6 digits from your authenticator app.",
    recovery: "Enter one recovery code.",
  },
} as const;

// The values of the form. Both codes are fields, and `mode` says which one counts. The code of
// the other mode may hold old input, so only the selected one is checked and sent.
export const signInSchema = z
  .object({
    login: z.string().trim().min(1, MESSAGES.login).max(MAX_LOGIN, MESSAGES.loginLong),
    password: z
      .string()
      .min(1, MESSAGES.password)
      .refine((value) => passwordLength(value) <= MAX_PASSWORD, MESSAGES.passwordLong),
    mode: z.enum(SIGN_IN_MODES),
    totp_code: z.string(),
    recovery_code: z.string(),
  })
  .superRefine((values, context) => {
    if (values.mode === "totp") {
      if (!TOTP_PATTERN.test(values.totp_code.replaceAll(WHITESPACE, ""))) {
        context.addIssue({ code: "custom", path: ["totp_code"], message: MESSAGES.totp });
      }
      return;
    }
    const squeezed = values.recovery_code.replaceAll(SEPARATORS, "");
    if (squeezed.length < RECOVERY_CODE_LENGTH || values.recovery_code.trim().length > MAX_RECOVERY_INPUT) {
      context.addIssue({ code: "custom", path: ["recovery_code"], message: MESSAGES.recovery });
    }
  });

export type SignInValues = z.input<typeof signInSchema>;

// The request body: the login, the password as typed, and exactly one code. The authenticator
// code goes without spaces. A recovery code goes as pasted, trimmed, and the API normalises it
// (case, spaces, hyphens).
export function toSignInRequest(values: SignInValues): SignInRequest {
  const { login, password } = values;
  return values.mode === "totp"
    ? { login, password, totp_code: values.totp_code.replaceAll(WHITESPACE, "") }
    : { login, password, recovery_code: values.recovery_code.trim() };
}

// Shows the field errors of a 422 on the form. The API reports "send exactly one code" for the
// whole body, so it names no field. It goes onto the code field of the selected mode, with fixed
// copy, and it is matched by its code, never by its loc. Every other error goes to the field its
// loc names, if the form shows that field. It returns true when at least one field was set.
export function applySignInProblem(
  problem: ApiProblem,
  setError: UseFormSetError<SignInValues>,
  mode: SignInMode,
): boolean {
  const codeField = mode === "totp" ? "totp_code" : "recovery_code";
  const named = new ApiProblem({
    status: problem.status,
    code: problem.code,
    title: problem.title,
    detail: problem.detail,
    correlationId: problem.correlationId,
    retryAfterSeconds: problem.retryAfterSeconds,
    errors: problem.errors.filter((error) => error.code !== EXACTLY_ONE_CODE),
  });
  const fieldSet = applyProblemToForm(named, setError, ["login", "password", codeField]);
  if (named.errors.length === problem.errors.length) {
    return fieldSet;
  }
  // A field error already on the code field says more, so it stays.
  if (!named.errors.some((error) => error.loc.at(-1) === codeField)) {
    setError(codeField, { type: EXACTLY_ONE_CODE, message: MESSAGES.exactlyOneCode[mode] });
  }
  return true;
}
