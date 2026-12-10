import { safeRedirectPath } from "@/shared/session/redirect";

// Where to go after sign-in, from the `redirect` parameter of the URL. The parameter is input
// from outside, so it must never send the owner to another site (an open redirect). The rule is
// safeRedirectPath, the one place that decides what a same-origin path is (it also refuses a
// backslash, a second slash anywhere, and control characters, which a browser strips from a URL).
// This adds only the fallback: anything unsafe, and anything that is not a string, goes to "/".
export function safeRedirect(raw: unknown): string {
  return safeRedirectPath(raw) ?? "/";
}
