import { client, getSession, signIn, signOut } from "@kanakku/api-client";
import { http, HttpResponse, type JsonBodyType } from "msw";
import { beforeEach, describe, expect, it } from "vitest";
import { setUpMockServer } from "@/test/server";
import { configureApiClient, parseRetryAfter } from "./client";
import { ApiProblem } from "./problem";

const CSRF_TOKEN = "csrf-token-for-test";
const SESSION_BODY = {
  absolute_expires_at: "2026-12-11T22:00:00Z",
  csrf_token: CSRF_TOKEN,
  login: "owner",
  session_id: "session-1",
  step_up_valid_until: null,
};

const server = setUpMockServer();
let csrfToken: string | null = null;

beforeEach(() => {
  csrfToken = CSRF_TOKEN;
  configureApiClient({ getCsrfToken: () => csrfToken });
});

interface SeenRequest {
  method: string;
  csrf: string | null;
  credentials: string;
}

function recordRequests(url: string): SeenRequest[] {
  const seen: SeenRequest[] = [];
  server.use(
    http.all(url, ({ request }) => {
      seen.push({
        method: request.method,
        csrf: request.headers.get("X-CSRF-Token"),
        credentials: request.credentials,
      });
      return HttpResponse.json({});
    }),
  );
  return seen;
}

// Awaits a call that must reject, and returns what it rejected with.
async function rejection(call: Promise<unknown>): Promise<unknown> {
  try {
    await call;
  } catch (error) {
    return error;
  }
  throw new Error("The call did not reject.");
}

function problemBody(overrides: Record<string, unknown> = {}) {
  return {
    type: "/problems/rate_limited",
    title: "Too many attempts.",
    status: 429,
    code: "rate_limited",
    correlation_id: "corr-123",
    ...overrides,
  };
}

function problemResponse(body: JsonBodyType, status: number, headers: Record<string, string> = {}) {
  return HttpResponse.json(body, { status, headers: { "Content-Type": "application/problem+json", ...headers } });
}

describe("configureApiClient: request headers", () => {
  it("adds X-CSRF-Token on POST but not on GET", async () => {
    server.use(
      http.get("/api/v1/auth/session", ({ request }) => {
        const csrf = request.headers.get("X-CSRF-Token");
        return HttpResponse.json({ ...SESSION_BODY, login: csrf ?? "no-csrf-header" });
      }),
      http.post("/api/v1/auth/sign-out", ({ request }) => {
        return HttpResponse.json({ csrf: request.headers.get("X-CSRF-Token") });
      }),
    );

    const read = await getSession({ throwOnError: true });
    const write = await signOut({ throwOnError: true });

    expect(read.data.login).toBe("no-csrf-header");
    expect(write.data).toEqual({ csrf: CSRF_TOKEN });
  });

  it.each(["POST", "PUT", "PATCH", "DELETE"] as const)("adds the token to %s", async (method) => {
    const seen = recordRequests("/api/v1/probe");

    await client.request({ method, url: "/api/v1/probe", throwOnError: true });

    expect(seen).toEqual([{ method, csrf: CSRF_TOKEN, credentials: "same-origin" }]);
  });

  it.each(["GET", "HEAD", "OPTIONS"] as const)("does not add the token to %s", async (method) => {
    const seen = recordRequests("/api/v1/probe");

    await client.request({ method, url: "/api/v1/probe", throwOnError: true });

    expect(seen).toEqual([{ method, csrf: null, credentials: "same-origin" }]);
  });

  it("reads the token again for every request, and sends none while there is none", async () => {
    const seen = recordRequests("/api/v1/probe");

    csrfToken = null;
    await client.post({ url: "/api/v1/probe", throwOnError: true });
    csrfToken = "second-token-for-test";
    await client.post({ url: "/api/v1/probe", throwOnError: true });

    expect(seen.map((request) => request.csrf)).toEqual([null, "second-token-for-test"]);
  });

  it("never sends the token to another origin", async () => {
    const seen: Array<string | null> = [];
    server.use(
      http.post("https://other.example/probe", ({ request }) => {
        seen.push(request.headers.get("X-CSRF-Token"));
        return HttpResponse.json({});
      }),
    );

    await client.post({ baseUrl: "https://other.example", url: "/probe", throwOnError: true });

    expect(seen).toEqual([null]);
  });

  it("uses same-origin credentials", async () => {
    const seen = recordRequests("/api/v1/auth/session");

    await getSession({ throwOnError: true });

    expect(seen.map((request) => request.credentials)).toEqual(["same-origin"]);
  });
});

describe("parseRetryAfter", () => {
  it.each([
    ["1", 1],
    ["900", 900],
    ["3600", 3600],
  ])("accepts %s seconds", (value, seconds) => {
    expect(parseRetryAfter(value)).toBe(seconds);
  });

  // The API never asks for more than 900 seconds. A wait of 3,600 seconds is the most the page
  // believes, so a bad proxy cannot make the copy say "Infinity seconds" or overflow setTimeout.
  it.each([
    ["no header", null],
    ["an empty value", ""],
    ["zero", "0"],
    ["a negative number", "-1"],
    ["a fraction", "1.5"],
    ["one second above the limit", "3601"],
    ["five digits above the limit", "99999"],
    ["six digits", "100000"],
    ["a value with leading zeros past five digits", "0000000001"],
    ["400 digits", "9".repeat(400)],
    ["a leading space", " 5"],
    ["a trailing space", "5 "],
    ["a unit", "5s"],
    ["an exponent", "1e3"],
    ["a plus sign", "+5"],
    ["a full-width digit", "\uFF15"],
    ["an HTTP date", "Fri, 11 Dec 2026 10:00:00 GMT"],
  ])("gives no wait for %s", (_name, value) => {
    expect(parseRetryAfter(value)).toBeUndefined();
  });
});

describe("configureApiClient: redirects", () => {
  // A redirect of an API request would send the CSRF header, and the body, to wherever the
  // response points. Nothing redirects /api today, so the client refuses every redirect.
  it.each([301, 302, 303, 307, 308])("fails a POST that the server redirects with %i, and sends no second request", async (status) => {
    const followed: Array<string | null> = [];
    server.use(
      http.post("/api/v1/probe", () => new HttpResponse(null, { status, headers: { Location: "https://other.example/leak" } })),
      http.all("https://other.example/leak", ({ request }) => {
        followed.push(request.headers.get("X-CSRF-Token"));
        return HttpResponse.json({});
      }),
    );

    const error = await rejection(client.post({ url: "/api/v1/probe", throwOnError: true }));

    expect(error).toBeInstanceOf(TypeError);
    expect(followed).toEqual([]);
  });

  it("does not follow a redirect to the same origin either", async () => {
    const seen = recordRequests("/api/v1/elsewhere");
    server.use(
      http.post("/api/v1/probe", () => new HttpResponse(null, { status: 307, headers: { Location: "/api/v1/elsewhere" } })),
    );

    await rejection(client.post({ url: "/api/v1/probe", throwOnError: true }));

    expect(seen).toEqual([]);
  });

  it("sets redirect to error in the client config", () => {
    expect(client.getConfig().redirect).toBe("error");
  });
});

describe("configureApiClient: responses", () => {
  it("returns the data of a successful response", async () => {
    server.use(http.get("/api/v1/auth/session", () => HttpResponse.json(SESSION_BODY)));

    const { data } = await getSession({ throwOnError: true });

    expect(data).toEqual(SESSION_BODY);
  });

  it("turns problem+json into ApiProblem with correlationId and retryAfterSeconds", async () => {
    server.use(
      http.post("/api/v1/auth/sign-in", () =>
        problemResponse(
          problemBody({
            detail: "Wait before you try again.",
            errors: [{ loc: ["body", "login"], code: "invalid", message: "Not valid." }],
          }),
          429,
          { "Retry-After": "42" },
        ),
      ),
    );

    const error = await rejection(signIn({ body: { login: "owner", password: "not-a-real-password" }, throwOnError: true }));

    expect(error).toBeInstanceOf(ApiProblem);
    expect(error).toMatchObject({
      status: 429,
      code: "rate_limited",
      title: "Too many attempts.",
      detail: "Wait before you try again.",
      correlationId: "corr-123",
      retryAfterSeconds: 42,
      errors: [{ loc: ["body", "login"], code: "invalid", message: "Not valid." }],
    });
  });

  it("returns an ApiProblem as the error when the call does not throw", async () => {
    server.use(http.get("/api/v1/auth/session", () => problemResponse(problemBody({ code: "unauthenticated" }), 401)));

    const result = await getSession();

    expect(result.error).toBeInstanceOf(ApiProblem);
  });

  it("leaves retryAfterSeconds unset when the response has no Retry-After header", async () => {
    server.use(http.get("/api/v1/auth/session", () => problemResponse(problemBody({ code: "unauthenticated" }), 401)));

    const error = await rejection(getSession({ throwOnError: true }));

    expect(error).toBeInstanceOf(ApiProblem);
    expect(error).toMatchObject({ status: 401, code: "unauthenticated" });
    expect((error as ApiProblem).retryAfterSeconds).toBeUndefined();
  });

  it("ignores a Retry-After that is not a whole number of seconds", async () => {
    server.use(
      http.get("/api/v1/auth/session", () =>
        problemResponse(problemBody(), 503, { "Retry-After": "Fri, 11 Dec 2026 10:00:00 GMT" }),
      ),
    );

    const error = await rejection(getSession({ throwOnError: true }));

    expect((error as ApiProblem).retryAfterSeconds).toBeUndefined();
  });

  it.each([
    ["above the limit", "3601"],
    ["400 digits", "9".repeat(400)],
    ["zero", "0"],
  ])("sets no retryAfterSeconds for a Retry-After that is %s", async (_name, retryAfter) => {
    server.use(
      http.post("/api/v1/auth/sign-in", () => problemResponse(problemBody(), 429, { "Retry-After": retryAfter })),
    );

    const error = await rejection(signIn({ body: { login: "owner", password: "not-a-real-password" }, throwOnError: true }));

    expect(error).toBeInstanceOf(ApiProblem);
    expect((error as ApiProblem).retryAfterSeconds).toBeUndefined();
  });

  it("turns a non-problem 500 into ApiProblem code unexpected, without the body text", async () => {
    const leaked = "secret-server-text";
    server.use(
      http.get("/api/v1/auth/session", () =>
        HttpResponse.text(`<html><body>${leaked}</body></html>`, { status: 500, headers: { "Content-Type": "text/html" } }),
      ),
    );

    const error = await rejection(getSession({ throwOnError: true }));

    expect(error).toBeInstanceOf(ApiProblem);
    const problem = error as ApiProblem;
    expect(problem.status).toBe(500);
    expect(problem.code).toBe("unexpected");
    expect(problem.detail).toBeUndefined();
    expect(problem.correlationId).toBeUndefined();
    expect(problem.errors).toEqual([]);
    expect(problem.message).not.toContain(leaked);
    expect(JSON.stringify(problem)).not.toContain(leaked);
  });

  it("does not trust a JSON body that is not served as problem+json", async () => {
    server.use(
      http.get("/api/v1/auth/session", () =>
        HttpResponse.json(problemBody({ code: "validation_failed", detail: "secret-server-text" }), { status: 422 }),
      ),
    );

    const error = await rejection(getSession({ throwOnError: true }));

    expect(error).toMatchObject({ status: 422, code: "unexpected" });
    expect(JSON.stringify(error)).not.toContain("secret-server-text");
  });

  it("does not trust a problem+json body that lacks the problem fields", async () => {
    server.use(
      http.get("/api/v1/auth/session", () => problemResponse({ code: 5, detail: "secret-server-text" }, 500)),
    );

    const error = await rejection(getSession({ throwOnError: true }));

    expect(error).toMatchObject({ status: 500, code: "unexpected" });
    expect(JSON.stringify(error)).not.toContain("secret-server-text");
  });

  it("reports the HTTP status of the response, and keeps Retry-After, for a non-problem 502", async () => {
    server.use(
      http.get("/api/v1/auth/session", () =>
        new HttpResponse(null, { status: 502, headers: { "Retry-After": "5" } }),
      ),
    );

    const error = await rejection(getSession({ throwOnError: true }));

    expect(error).toMatchObject({ status: 502, code: "unexpected", retryAfterSeconds: 5 });
  });

  it("leaves a network failure alone", async () => {
    server.use(http.get("/api/v1/auth/session", () => HttpResponse.error()));

    const error = await rejection(getSession({ throwOnError: true }));

    expect(error).toBeInstanceOf(TypeError);
    expect(error).not.toBeInstanceOf(ApiProblem);
  });

  it("registers its interceptors once, however often it is configured", () => {
    configureApiClient({ getCsrfToken: () => csrfToken });
    configureApiClient({ getCsrfToken: () => csrfToken });

    const registered = (fns: Array<unknown>) => fns.filter((fn) => fn !== null).length;
    expect(registered(client.interceptors.request.fns)).toBe(1);
    expect(registered(client.interceptors.error.fns)).toBe(1);
  });
});
