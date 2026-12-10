import { describe, expect, it } from "vitest";
import { safeRedirectPath, signInUrl } from "./redirect";

// Values an attacker may put in the redirect parameter, so that sign-in sends the owner to
// another site. The sign-in page reads the parameter through safeRedirect, which uses
// safeRedirectPath, so both must drop every one.
const HOSTILE = [
  "//evil.example",
  "//evil.example/x",
  "///evil.example",
  "/ok//evil.example",
  "https://evil.example/x",
  "http://evil.example",
  "javascript:alert(1)",
  "data:text/html,x",
  "evil.example/x",
  "\\\\evil.example",
  "/\\evil.example",
  "/\t/evil.example",
  "/\n/evil.example",
  "/\r/evil.example",
  " //evil.example",
  "/ok\u0000",
  "../secret",
  "",
] as const;

const NOT_STRINGS = [undefined, null, 42, true, {}, ["/ok"]] as const;

describe("safeRedirectPath", () => {
  it.each(["/", "/accounts", "/settings/security", "/accounts?tab=cash&page=2", "/accounts#top", "/a%20b"])(
    "keeps the same-origin path %s",
    (path) => {
      expect(safeRedirectPath(path)).toBe(path);
    },
  );

  it.each(HOSTILE)("drops the hostile value %j", (value) => {
    expect(safeRedirectPath(value)).toBeNull();
  });

  it.each(NOT_STRINGS)("drops a value that is not a string: %j", (value) => {
    expect(safeRedirectPath(value)).toBeNull();
  });
});

describe("signInUrl", () => {
  it("puts the current path in the redirect parameter, encoded", () => {
    expect(signInUrl("/accounts?tab=cash&page=2#top")).toBe("/sign-in?redirect=%2Faccounts%3Ftab%3Dcash%26page%3D2%23top");
  });

  it.each(HOSTILE)("leaves the redirect out for the hostile value %j", (value) => {
    expect(signInUrl(value)).toBe("/sign-in");
  });

  it("round-trips through safeRedirectPath", () => {
    const url = new URL(signInUrl("/accounts?tab=cash"), "https://kanakku.test");

    expect(safeRedirectPath(url.searchParams.get("redirect"))).toBe("/accounts?tab=cash");
  });

  it("leaves the redirect out for the start page, which is where sign-in goes anyway", () => {
    expect(signInUrl("/")).toBe("/sign-in");
  });

  it("does not send the sign-in page back to itself", () => {
    expect(signInUrl("/sign-in")).toBe("/sign-in");
    expect(signInUrl("/sign-in?redirect=%2Faccounts")).toBe("/sign-in");
    expect(signInUrl("/sign-in#top")).toBe("/sign-in");
  });
});
