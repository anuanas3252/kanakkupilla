import { z } from "zod";

// The limits of the credential forms. The password limits are the API's: 12 to 1,024 characters
// after NFKC, counted in code points. The forms never trim or change a password.
const MIN_PASSWORD = 12;
const MAX_PASSWORD = 1024;

// ASCII digits only. In JavaScript `\d` never matches another script's digits.
const TOTP_PATTERN = /^\d{6}$/u;
const WHITESPACE = /\s+/gu;

export const MESSAGES = {
  passwordRequired: "Enter your password.",
  newPasswordShort: `Use at least ${String(MIN_PASSWORD)} characters.`,
  newPasswordLong: "Use at most 1,024 characters.",
  passwordsDiffer: "The passwords do not match.",
  totpCode: "Enter the 6 digits from your authenticator app.",
} as const;

// An authenticator app shows its code as "123 456", so the form drops the spaces before it checks
// the code and before it sends it.
export function toTotpCode(value: string): string {
  return value.replaceAll(WHITESPACE, "");
}

export function isTotpCode(value: string): boolean {
  return TOTP_PATTERN.test(toTotpCode(value));
}

export const totpCodeField = z.string().refine(isTotpCode, MESSAGES.totpCode);

// The number of characters the API counts: code points after NFKC.
function passwordLength(value: string): number {
  return Array.from(value.normalize("NFKC")).length;
}

export const stepUpSchema = z.object({
  password: z.string().min(1, MESSAGES.passwordRequired).max(MAX_PASSWORD, MESSAGES.newPasswordLong),
  totp_code: totpCodeField,
});

export type StepUpValues = z.input<typeof stepUpSchema>;

export const confirmCodeSchema = z.object({ totp_code: totpCodeField });

export type ConfirmCodeValues = z.input<typeof confirmCodeSchema>;

export const changePasswordSchema = z
  .object({
    new_password: z.string(),
    confirm_password: z.string(),
  })
  .superRefine((values, context) => {
    const length = passwordLength(values.new_password);
    if (length < MIN_PASSWORD) {
      context.addIssue({ code: "custom", path: ["new_password"], message: MESSAGES.newPasswordShort });
    } else if (length > MAX_PASSWORD) {
      context.addIssue({ code: "custom", path: ["new_password"], message: MESSAGES.newPasswordLong });
    }
    if (values.confirm_password !== values.new_password) {
      context.addIssue({ code: "custom", path: ["confirm_password"], message: MESSAGES.passwordsDiffer });
    }
  });

export type ChangePasswordValues = z.input<typeof changePasswordSchema>;
