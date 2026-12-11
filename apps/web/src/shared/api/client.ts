import { client, zProblem } from "@kanakku/api-client";
import { ApiProblem } from "./problem";

export const CSRF_HEADER = "X-CSRF-Token";

// Every unsafe method needs the CSRF header (ARCHITECTURE 11.2). The safe methods never do.
const UNSAFE_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

const PROBLEM_MEDIA_TYPE = "application/problem+json";

type RequestInterceptor = Parameters<typeof client.interceptors.request.use>[0];
type ErrorInterceptor = Parameters<typeof client.interceptors.error.use>[0];

let installed: { request: RequestInterceptor; error: ErrorInterceptor } | null = null;

function isSameOrigin(url: string): boolean {
  return new URL(url).origin === globalThis.location.origin;
}

function isProblemJson(response: Response): boolean {
  const mediaType = response.headers.get("Content-Type")?.split(";")[0]?.trim().toLowerCase();
  return mediaType === PROBLEM_MEDIA_TYPE;
}

// The longest wait the page believes. The API asks for 900 seconds at most, so a larger value
// comes from a proxy or a fault. Capping it keeps the copy readable and keeps the wait far below
// the largest delay a timer can hold.
const MAX_RETRY_AFTER_SECONDS = 3600;

// Retry-After as a whole number of seconds from 1 to 3600. The HTTP-date form is not used by the
// API. Any other value gives no wait, and the page then says "Try again later."
export function parseRetryAfter(value: string | null): number | undefined {
  if (value === null || !/^\d{1,5}$/u.test(value)) {
    return undefined;
  }
  const seconds = Number.parseInt(value, 10);
  return seconds >= 1 && seconds <= MAX_RETRY_AFTER_SECONDS ? seconds : undefined;
}

// The generated client throws the parsed body (or the body text) of a non-2xx response. This
// turns it into an ApiProblem. Only a body served as problem+json that matches the contract
// schema is believed. Anything else, such as a proxy error page, becomes code "unexpected" with
// no text from the body. A failure with no response (a network error) passes through.
function toApiProblem(error: unknown, response: Response | undefined): unknown {
  if (error instanceof ApiProblem || response === undefined || response.ok) {
    return error;
  }
  const { status } = response;
  const retryAfterSeconds = parseRetryAfter(response.headers.get("Retry-After"));
  if (isProblemJson(response)) {
    const parsed = zProblem.safeParse(error);
    if (parsed.success) {
      const body = parsed.data;
      return new ApiProblem({
        status,
        code: body.code,
        title: body.title,
        detail: body.detail ?? undefined,
        correlationId: body.correlation_id,
        errors: body.errors ?? [],
        retryAfterSeconds,
      });
    }
  }
  return new ApiProblem({ status, code: "unexpected", title: "Unexpected response", retryAfterSeconds });
}

// Sets up the one generated client. Call it once at start-up. Calling it again replaces the
// first setup, so the interceptors never pile up. `getCsrfToken` is read for every request.
export function configureApiClient({ getCsrfToken }: { getCsrfToken: () => string | null }): void {
  // Every request goes to this origin, and the browser sends the cookie to it only. A redirect is
  // an error, so the CSRF header and the body never go to another URL than the one the page chose.
  client.setConfig({ baseUrl: globalThis.location.origin, credentials: "same-origin", redirect: "error" });

  if (installed !== null) {
    client.interceptors.request.eject(installed.request);
    client.interceptors.error.eject(installed.error);
  }

  const request: RequestInterceptor = (outgoing) => {
    if (UNSAFE_METHODS.has(outgoing.method) && isSameOrigin(outgoing.url)) {
      const token = getCsrfToken();
      if (token !== null) {
        outgoing.headers.set(CSRF_HEADER, token);
      }
    }
    return outgoing;
  };
  const error: ErrorInterceptor = toApiProblem;

  client.interceptors.request.use(request);
  client.interceptors.error.use(error);
  installed = { request, error };
}
