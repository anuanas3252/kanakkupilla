// The sign-in page takes a `redirect` parameter: where to go after sign-in. A parameter is input
// from the URL, so it must never send the owner to another site (an open redirect). Only a
// same-origin path is allowed. This file holds the one rule, safeRedirectPath. The sign-in page
// reads the parameter through safeRedirect (shared/navigation), which adds only a fallback to "/".

export const SIGN_IN_PATH = "/sign-in";

// Resolving against this origin shows whether a value stays on the origin of the app.
const PROBE_ORIGIN = "https://kanakku.invalid";

const BACKSLASH = 0x5c;

// A browser drops tabs and line breaks inside a URL and reads a backslash as a slash, so each of
// them can turn "/x" into "//host".
function hasUnsafeCharacter(value: string): boolean {
  for (let index = 0; index < value.length; index += 1) {
    const code = value.charCodeAt(index);
    if (code < 0x20 || code === 0x7f || code === BACKSLASH) {
      return true;
    }
  }
  return false;
}

// Returns the value when it is a same-origin path (with an optional query and hash), and null for
// anything else. It starts with one "/", and it never holds "//", a backslash or a control
// character, so it carries no scheme and no host.
export function safeRedirectPath(value: unknown): string | null {
  if (typeof value !== "string" || !value.startsWith("/") || value.includes("//") || hasUnsafeCharacter(value)) {
    return null;
  }
  try {
    return new URL(value, PROBE_ORIGIN).origin === PROBE_ORIGIN ? value : null;
  } catch {
    return null;
  }
}

// The sign-in URL for a page the owner was on. It carries the page as the redirect parameter
// when the page is a safe path. The start page and the sign-in page itself carry nothing.
export function signInUrl(currentPath: string): string {
  const path = safeRedirectPath(currentPath);
  if (path === null || path === "/" || new URL(path, PROBE_ORIGIN).pathname === SIGN_IN_PATH) {
    return SIGN_IN_PATH;
  }
  return `${SIGN_IN_PATH}?redirect=${encodeURIComponent(path)}`;
}
