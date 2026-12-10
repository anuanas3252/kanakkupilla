import type { FieldValues, Path, UseFormSetError } from "react-hook-form";

// One field error of a problem body. `loc` is the path to the field, such as ["body", "login"].
export interface FieldProblem {
  readonly loc: ReadonlyArray<string | number>;
  readonly code: string;
  readonly message: string;
}

export interface ApiProblemInit {
  status: number;
  code: string;
  title: string;
  detail?: string;
  correlationId?: string;
  errors?: ReadonlyArray<FieldProblem>;
  retryAfterSeconds?: number;
}

// What the API client throws for every non-2xx response (AD-18, RFC 9457). The text fields come
// from a problem+json body that passed the contract schema. For any other body the client builds
// code "unexpected" and no text, so server text never reaches the user from an unknown source.
export class ApiProblem extends Error {
  readonly status: number;
  readonly code: string;
  readonly title: string;
  readonly detail?: string;
  readonly correlationId?: string;
  readonly errors: ReadonlyArray<FieldProblem>;
  readonly retryAfterSeconds?: number;

  constructor(init: ApiProblemInit) {
    super(init.title);
    this.name = "ApiProblem";
    this.status = init.status;
    this.code = init.code;
    this.title = init.title;
    this.detail = init.detail;
    this.correlationId = init.correlationId;
    this.errors = init.errors ?? [];
    this.retryAfterSeconds = init.retryAfterSeconds;
  }
}

// Shows the field errors of a problem on a form. An error belongs to a field when the last
// segment of its `loc` is that field's name. A field shows its first error. It returns true when
// at least one field was set, so the caller shows a form-level message when it returns false.
export function applyProblemToForm<T extends FieldValues>(
  problem: ApiProblem,
  setError: UseFormSetError<T>,
  fields: ReadonlyArray<Path<NoInfer<T>>>,
): boolean {
  const done = new Set<string>();
  for (const error of problem.errors) {
    const name = error.loc.at(-1);
    if (typeof name !== "string" || done.has(name)) {
      continue;
    }
    const field = fields.find((candidate) => candidate === name);
    if (field === undefined) {
      continue;
    }
    setError(field, { type: error.code, message: error.message });
    done.add(name);
  }
  return done.size > 0;
}
