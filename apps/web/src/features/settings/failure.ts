import { ApiProblem } from "@/shared/api";

// What a form tells the owner when a request fails. The copy is fixed, and nothing of the server's
// error text reaches the page, so a response cannot put its own words there.
export const GENERIC_FAILURE = "Something went wrong. Try again.";

const STEP_UP_REQUIRED = "step_up_required";

// The 401 that says the session is fine and a recent step-up is missing (SR-32).
export function isStepUpRequired(error: unknown): error is ApiProblem {
  return error instanceof ApiProblem && error.status === 401 && error.code === STEP_UP_REQUIRED;
}

function secondsText(count: number): string {
  return `${String(count)} ${count === 1 ? "second" : "seconds"}`;
}

// The notice for a failed request: the wait when the API throttled it (429 with Retry-After),
// otherwise `fallback`.
export function failureMessage(error: unknown, fallback: string = GENERIC_FAILURE): string {
  if (error instanceof ApiProblem && error.status === 429) {
    const wait = error.retryAfterSeconds;
    return wait !== undefined && wait >= 1
      ? `Too many attempts. Try again in ${secondsText(wait)}.`
      : "Too many attempts. Try again later.";
  }
  return fallback;
}
