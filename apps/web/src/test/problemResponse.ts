import { HttpResponse } from "msw";

// A signed-in session as the API returns it. The token is a fake of the test.
export const SESSION = {
  absolute_expires_at: "2026-12-11T22:00:00Z",
  csrf_token: "csrf-token-for-test",
  login: "owner",
  session_id: "0198f0a0-0000-7000-8000-000000000001",
  step_up_valid_until: null,
};

// An error response as the API writes it: a problem+json body with the given status and code.
export function problemResponse(
  status: number,
  code: string,
  extra: Record<string, unknown> = {},
  headers: Record<string, string> = {},
) {
  return HttpResponse.json(
    {
      type: `/problems/${code}`,
      title: "Title from the server",
      status,
      code,
      correlation_id: "corr-1",
      ...extra,
    },
    { status, headers: { "Content-Type": "application/problem+json", ...headers } },
  );
}

export const stepUpRequired = () => problemResponse(401, "step_up_required");
export const unauthenticated = () => problemResponse(401, "unauthenticated", { detail: "Sign-in failed." });
