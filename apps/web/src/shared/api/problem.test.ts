import type { UseFormSetError } from "react-hook-form";
import { describe, expect, it, vi } from "vitest";
import { ApiProblem, applyProblemToForm } from "./problem";

interface SignInValues {
  login: string;
  password: string;
}

const FIELDS = ["login", "password"] as const;

// A spy that is typed as the setError of a form, so the form values type is inferred from it.
function formSpy() {
  const spy = vi.fn();
  const setError: UseFormSetError<SignInValues> = spy;
  return { spy, setError };
}

function problemWithErrors(errors: ApiProblem["errors"]): ApiProblem {
  return new ApiProblem({ status: 422, code: "validation_failed", title: "Check the form.", errors });
}

describe("ApiProblem", () => {
  it("is an Error that carries the problem fields", () => {
    const problem = new ApiProblem({
      status: 429,
      code: "rate_limited",
      title: "Too many attempts.",
      detail: "Wait before you try again.",
      correlationId: "corr-1",
      retryAfterSeconds: 30,
    });

    expect(problem).toBeInstanceOf(Error);
    expect(problem).toBeInstanceOf(ApiProblem);
    expect(problem.name).toBe("ApiProblem");
    expect(problem.message).toBe("Too many attempts.");
    expect(problem.status).toBe(429);
    expect(problem.code).toBe("rate_limited");
    expect(problem.title).toBe("Too many attempts.");
    expect(problem.detail).toBe("Wait before you try again.");
    expect(problem.correlationId).toBe("corr-1");
    expect(problem.retryAfterSeconds).toBe(30);
  });

  it("has no field errors unless it is given some", () => {
    const problem = new ApiProblem({ status: 500, code: "unexpected", title: "Unexpected response" });

    expect(problem.errors).toEqual([]);
    expect(problem.detail).toBeUndefined();
    expect(problem.correlationId).toBeUndefined();
    expect(problem.retryAfterSeconds).toBeUndefined();
  });
});

describe("applyProblemToForm", () => {
  it("sets a field error for each error whose last loc segment is a form field", () => {
    const { spy, setError } = formSpy();
    const problem = problemWithErrors([
      { loc: ["body", "login"], code: "too_short", message: "Use at least 3 characters." },
      { loc: ["body", "password"], code: "required", message: "Enter your password." },
    ]);

    expect(applyProblemToForm(problem, setError, FIELDS)).toBe(true);

    expect(spy).toHaveBeenCalledTimes(2);
    expect(spy).toHaveBeenCalledWith("login", { type: "too_short", message: "Use at least 3 characters." });
    expect(spy).toHaveBeenCalledWith("password", { type: "required", message: "Enter your password." });
  });

  it("returns false and sets nothing when no error names a field of the form", () => {
    const { spy, setError } = formSpy();
    const problem = problemWithErrors([{ loc: ["body", "recovery_code"], code: "invalid", message: "Not valid." }]);

    expect(applyProblemToForm(problem, setError, FIELDS)).toBe(false);
    expect(spy).not.toHaveBeenCalled();
  });

  it("returns false for a problem without field errors", () => {
    const { spy, setError } = formSpy();
    const problem = new ApiProblem({ status: 401, code: "unauthenticated", title: "Sign-in failed." });

    expect(applyProblemToForm(problem, setError, FIELDS)).toBe(false);
    expect(spy).not.toHaveBeenCalled();
  });

  it("skips an error for a field that is not in the list and still sets the others", () => {
    const { spy, setError } = formSpy();
    const problem = problemWithErrors([
      { loc: ["body", "recovery_code"], code: "invalid", message: "Not valid." },
      { loc: ["body", "login"], code: "too_short", message: "Use at least 3 characters." },
    ]);

    expect(applyProblemToForm(problem, setError, FIELDS)).toBe(true);
    expect(spy).toHaveBeenCalledTimes(1);
    expect(spy).toHaveBeenCalledWith("login", { type: "too_short", message: "Use at least 3 characters." });
  });

  it("shows the first error of a field and ignores a later one for the same field", () => {
    const { spy, setError } = formSpy();
    const problem = problemWithErrors([
      { loc: ["body", "login"], code: "too_short", message: "Use at least 3 characters." },
      { loc: ["body", "login"], code: "invalid_characters", message: "Use letters and digits." },
    ]);

    expect(applyProblemToForm(problem, setError, FIELDS)).toBe(true);
    expect(spy).toHaveBeenCalledTimes(1);
    expect(spy).toHaveBeenCalledWith("login", { type: "too_short", message: "Use at least 3 characters." });
  });

  it("reads the last segment of a loc that ends in an index and ignores an empty loc", () => {
    const { spy, setError } = formSpy();
    const problem = problemWithErrors([
      { loc: ["body", "login", 0], code: "invalid", message: "Not valid." },
      { loc: [], code: "invalid", message: "Not valid." },
    ]);

    expect(applyProblemToForm(problem, setError, FIELDS)).toBe(false);
    expect(spy).not.toHaveBeenCalled();
  });
});
