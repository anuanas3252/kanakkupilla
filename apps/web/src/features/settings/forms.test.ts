import { describe, expect, it } from "vitest";
import { changePasswordSchema, stepUpSchema } from "./forms";

// U+1F600 is one code point and two UTF-16 units. The server counts code points after NFKC.
const EMOJI = String.fromCodePoint(0x1f600);
// U+FB01 (a ligature) becomes the two letters "fi" under NFKC.
const LIGATURE = "\uFB01";
// "e" and a combining accent are 2 code points that NFKC composes into 1.
const ACCENTED = "e\u0301";

function stepUpIssues(password: string): string[] {
  const result = stepUpSchema.safeParse({ password, totp_code: "123456" });
  return result.success ? [] : result.error.issues.map((issue) => String(issue.path[0]));
}

function changeIssues(newPassword: string, confirm = newPassword): Record<string, string> {
  const result = changePasswordSchema.safeParse({ new_password: newPassword, confirm_password: confirm });
  const found: Record<string, string> = {};
  if (!result.success) {
    for (const issue of result.error.issues) {
      found[String(issue.path[0])] ??= issue.message;
    }
  }
  return found;
}

describe("stepUpSchema password", () => {
  it("counts code points after NFKC, like the server", () => {
    expect(stepUpIssues(EMOJI.repeat(600))).toEqual([]);
    expect(stepUpIssues(EMOJI.repeat(1024))).toEqual([]);
    expect(stepUpIssues(EMOJI.repeat(1025))).toEqual(["password"]);
    expect(stepUpIssues(ACCENTED.repeat(600))).toEqual([]);
    expect(stepUpIssues(ACCENTED.repeat(1025))).toEqual(["password"]);
    expect(stepUpIssues(LIGATURE.repeat(512))).toEqual([]);
    expect(stepUpIssues(LIGATURE.repeat(513))).toEqual(["password"]);
  });

  it("needs a password, and sets no minimum", () => {
    expect(stepUpIssues("")).toEqual(["password"]);
    expect(stepUpIssues("x".repeat(11))).toEqual([]);
  });

  it("never trims", () => {
    expect(stepUpIssues(" ")).toEqual([]);
  });
});

describe("changePasswordSchema new password", () => {
  it("counts code points after NFKC, like the server", () => {
    expect(changeIssues(EMOJI.repeat(600))).toEqual({});
    expect(changeIssues(EMOJI.repeat(1024))).toEqual({});
    expect(changeIssues(EMOJI.repeat(1025))).toHaveProperty("new_password", "Use at most 1,024 characters.");
    expect(changeIssues(ACCENTED.repeat(600))).toEqual({});
    expect(changeIssues(ACCENTED.repeat(1025))).toHaveProperty("new_password", "Use at most 1,024 characters.");
    expect(changeIssues(LIGATURE.repeat(512))).toEqual({});
    expect(changeIssues(LIGATURE.repeat(513))).toHaveProperty("new_password", "Use at most 1,024 characters.");
  });

  it("needs at least 12 code points", () => {
    expect(changeIssues("x".repeat(11))).toHaveProperty("new_password", "Use at least 12 characters.");
    expect(changeIssues("x".repeat(12))).toEqual({});
    expect(changeIssues(EMOJI.repeat(11))).toHaveProperty("new_password", "Use at least 12 characters.");
    expect(changeIssues(EMOJI.repeat(12))).toEqual({});
  });
});
