import { describe, expect, it, vi } from "vitest";
import { ApiProblem } from "@/shared/api";
import { applySignInProblem, signInSchema, type SignInValues, toSignInRequest } from "./forms";

function values(overrides: Partial<SignInValues> = {}): SignInValues {
  return {
    login: "owner",
    password: "not-a-real-password",
    mode: "totp",
    totp_code: "123456",
    recovery_code: "",
    ...overrides,
  };
}

// The first message of each field that failed, by field name.
function failures(input: SignInValues): Record<string, string> {
  const result = signInSchema.safeParse(input);
  if (result.success) {
    return {};
  }
  const found: Record<string, string> = {};
  for (const issue of result.error.issues) {
    const field = String(issue.path[0]);
    found[field] ??= issue.message;
  }
  return found;
}

describe("signInSchema", () => {
  it("accepts a login, a password and a 6 digit authenticator code", () => {
    expect(signInSchema.safeParse(values()).success).toBe(true);
  });

  it("accepts a login, a password and a recovery code", () => {
    const input = values({ mode: "recovery", totp_code: "", recovery_code: "abcd-efgh-ijkl" });

    expect(signInSchema.safeParse(input).success).toBe(true);
  });

  it("needs a login of 1 to 128 characters", () => {
    expect(failures(values({ login: "" }))).toHaveProperty("login");
    expect(failures(values({ login: "   " }))).toHaveProperty("login");
    expect(failures(values({ login: "a".repeat(129) }))).toHaveProperty("login");
    expect(failures(values({ login: "a" }))).toEqual({});
    expect(failures(values({ login: "a".repeat(128) }))).toEqual({});
  });

  it("needs a password of 1 to 1024 characters", () => {
    expect(failures(values({ password: "" }))).toHaveProperty("password");
    expect(failures(values({ password: "x".repeat(1025) }))).toHaveProperty("password");
    expect(failures(values({ password: "x" }))).toEqual({});
    expect(failures(values({ password: "x".repeat(1024) }))).toEqual({});
  });

  // The server counts code points after NFKC. The form must count the same way, or it refuses a
  // password that the API accepted when the owner set it.
  it("counts the password in code points after NFKC, like the server", () => {
    const emoji = String.fromCodePoint(0x1f600);

    expect(failures(values({ password: emoji.repeat(600) }))).toEqual({});
    expect(failures(values({ password: emoji.repeat(1024) }))).toEqual({});
    expect(failures(values({ password: emoji.repeat(1025) }))).toHaveProperty("password");
    // "e" and a combining accent (2 code points) compose to one: 600 of them are 600 characters,
    // so the API accepts them, and the form must not refuse them.
    const accented = "e\u0301";
    expect(failures(values({ password: accented.repeat(600) }))).toEqual({});
    expect(failures(values({ password: accented.repeat(1025) }))).toHaveProperty("password");
    // U+FB01 is two letters after NFKC: 513 of them are 1,026 characters.
    expect(failures(values({ password: "\uFB01".repeat(512) }))).toEqual({});
    expect(failures(values({ password: "\uFB01".repeat(513) }))).toHaveProperty("password");
  });

  it("sets no minimum on the password, so an old short password can still sign in", () => {
    expect(failures(values({ password: "x".repeat(11) }))).toEqual({});
  });

  it("needs a code of exactly 6 ASCII digits in the authenticator mode", () => {
    for (const code of ["", "12345", "1234567", "12345a", "١٢٣٤٥٦", "12-456"]) {
      expect(failures(values({ totp_code: code }))).toHaveProperty("totp_code");
    }
    expect(failures(values({ totp_code: "000000" }))).toEqual({});
  });

  it("needs at least 12 characters of recovery code in the recovery mode", () => {
    const recovery = (code: string) => values({ mode: "recovery", totp_code: "", recovery_code: code });

    expect(failures(recovery(""))).toHaveProperty("recovery_code");
    expect(failures(recovery("abcd-efgh"))).toHaveProperty("recovery_code");
    expect(failures(recovery("abcdefghijk"))).toHaveProperty("recovery_code");
    expect(failures(recovery("abcdefghijkl"))).toEqual({});
    expect(failures(recovery("abcd efgh ijkl"))).toEqual({});
    // The longest input the API takes is 32 characters.
    expect(failures(recovery("a".repeat(32)))).toEqual({});
    expect(failures(recovery("a".repeat(33)))).toHaveProperty("recovery_code");
  });

  it("checks only the code of the selected mode", () => {
    expect(failures(values({ mode: "totp", totp_code: "123456", recovery_code: "short" }))).toEqual({});
    expect(failures(values({ mode: "recovery", totp_code: "nope", recovery_code: "abcd-efgh-ijkl" }))).toEqual({});
  });

  it("reports every invalid field at once", () => {
    expect(Object.keys(failures(values({ login: "", password: "", totp_code: "" }))).sort()).toEqual([
      "login",
      "password",
      "totp_code",
    ]);
  });

  it("refuses a mode other than totp and recovery", () => {
    // @ts-expect-error "backup" is not a mode.
    expect(signInSchema.safeParse(values({ mode: "backup" })).success).toBe(false);
  });
});

describe("toSignInRequest", () => {
  it("sends the login, the password and the authenticator code, and no recovery code", () => {
    expect(toSignInRequest(values({ recovery_code: "abcd-efgh-ijkl" }))).toEqual({
      login: "owner",
      password: "not-a-real-password",
      totp_code: "123456",
    });
  });

  it("sends the login, the password and the recovery code, and no authenticator code", () => {
    const request = toSignInRequest(values({ mode: "recovery", totp_code: "123456", recovery_code: "abcd-efgh-ijkl" }));

    expect(request).toEqual({ login: "owner", password: "not-a-real-password", recovery_code: "abcd-efgh-ijkl" });
  });

  it("sends the password exactly as typed, with its spaces and its case", () => {
    const password = "  Pa ss\tw0rd é☃  ";

    expect(toSignInRequest(values({ password })).password).toBe(password);
  });

  it("drops spaces from a pasted authenticator code, which apps show as '123 456'", () => {
    expect(toSignInRequest(values({ totp_code: " 123 456 " })).totp_code).toBe("123456");
  });

  it("trims a pasted recovery code and leaves the rest to the API, which normalises it", () => {
    const request = toSignInRequest(values({ mode: "recovery", recovery_code: "  ABCD-EFGH-IJKL \n" }));

    expect(request.recovery_code).toBe("ABCD-EFGH-IJKL");
  });
});

describe("applySignInProblem", () => {
  function validation(errors: ApiProblem["errors"]) {
    return new ApiProblem({ status: 422, code: "validation_failed", title: "Validation failed", errors });
  }

  it("shows a field error on its field", () => {
    const setError = vi.fn();
    const problem = validation([{ loc: ["body", "login"], code: "string_too_long", message: "Use at most 128 characters." }]);

    expect(applySignInProblem(problem, setError, "totp")).toBe(true);

    expect(setError).toHaveBeenCalledExactlyOnceWith("login", {
      type: "string_too_long",
      message: "Use at most 128 characters.",
    });
  });

  it.each([
    ["totp", "totp_code"],
    ["recovery", "recovery_code"],
  ] as const)("puts exactly_one_code on the code field of the %s mode, by its code and not its loc", (mode, field) => {
    const setError = vi.fn();
    // The API reports the model, so the location is the body and names no field.
    const problem = validation([
      { loc: ["body"], code: "exactly_one_code", message: "Send exactly one of totp_code and recovery_code." },
    ]);

    expect(applySignInProblem(problem, setError, mode)).toBe(true);

    expect(setError).toHaveBeenCalledExactlyOnceWith(field, expect.objectContaining({ type: "exactly_one_code" }));
  });

  it("shows fixed copy for exactly_one_code and never the server's message", () => {
    const setError = vi.fn();
    const problem = validation([{ loc: ["body"], code: "exactly_one_code", message: "Server text that must not show." }]);

    applySignInProblem(problem, setError, "totp");

    const [, error] = setError.mock.calls[0] as [string, { message: string }];
    expect(error.message).not.toContain("Server text");
    expect(error.message).not.toBe("");
  });

  it("maps exactly_one_code by code even when the loc names another field", () => {
    const setError = vi.fn();
    const problem = validation([{ loc: ["body", "login"], code: "exactly_one_code", message: "x" }]);

    applySignInProblem(problem, setError, "recovery");

    expect(setError).toHaveBeenCalledExactlyOnceWith("recovery_code", expect.anything());
  });

  it("returns false and sets nothing when no error belongs to a field of the form", () => {
    const setError = vi.fn();
    const problem = validation([{ loc: ["body", "nickname"], code: "extra_forbidden", message: "Extra inputs." }]);

    expect(applySignInProblem(problem, setError, "totp")).toBe(false);
    expect(applySignInProblem(validation([]), setError, "totp")).toBe(false);
    expect(setError).not.toHaveBeenCalled();
  });

  it("does not set a field twice when exactly_one_code and a field error both name it", () => {
    const setError = vi.fn();
    const problem = validation([
      { loc: ["body", "totp_code"], code: "string_pattern_mismatch", message: "Use 6 digits." },
      { loc: ["body"], code: "exactly_one_code", message: "x" },
    ]);

    applySignInProblem(problem, setError, "totp");

    expect(setError).toHaveBeenCalledTimes(1);
    expect(setError).toHaveBeenCalledWith("totp_code", { type: "string_pattern_mismatch", message: "Use 6 digits." });
  });
});
