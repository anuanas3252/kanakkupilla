import { describe, expect, it } from "vitest";
import { safeRedirectPath } from "@/shared/session/redirect";
import { safeRedirect } from "./safeRedirect";

describe("safeRedirect", () => {
  it.each([
    ["/settings/security", "/settings/security"],
    ["//evil.com", "/"],
    ["https://evil.com", "/"],
    ["/\\evil.com", "/"],
    [42, "/"],
  ])("safeRedirect(%s) = %s", (raw, out) => {
    expect(safeRedirect(raw)).toBe(out);
  });

  it.each(["/accounts?tab=cash&page=2", "/accounts#top", "/a%20b", "/"])("keeps the same-origin path %s", (path) => {
    expect(safeRedirect(path)).toBe(path);
  });

  // A browser drops a tab or a line break inside a URL, so "/<TAB>/evil.com" would become
  // "//evil.com". A path with a control character is refused whole.
  it.each(["/\t/evil.com", "/\n/evil.com", "/\r/evil.com", "/ok\u0000", "/ok\u007f"])(
    "drops %j, because a control character can hide a second slash",
    (raw) => {
      expect(safeRedirect(raw)).toBe("/");
    },
  );

  it.each(["/ok//evil.com", "///evil.com", "\\\\evil.com", "javascript:alert(1)", "data:text/html,x", " //evil.com", "", "evil.com"])(
    "drops the other hostile value %j",
    (raw) => {
      expect(safeRedirect(raw)).toBe("/");
    },
  );

  it.each([undefined, null, true, {}, ["/ok"]])("drops a value that is not a string: %j", (raw) => {
    expect(safeRedirect(raw)).toBe("/");
  });

  // There is one implementation of the rule. safeRedirect adds only the fallback.
  it.each(["/settings/security", "//evil.com", "/\t/evil.com", "/a?b=c", 7, null])(
    "agrees with safeRedirectPath for %j",
    (raw) => {
      expect(safeRedirect(raw)).toBe(safeRedirectPath(raw) ?? "/");
    },
  );
});
