import { afterEach, describe, expect, it, vi } from "vitest";
import "./zodConfig";
import { z } from "zod";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("zodConfig", () => {
  it("turns off the compiled parsers of zod", () => {
    expect(z.config().jitless).toBe(true);
  });

  // SR-24: the CSP has no 'unsafe-eval'. Chromium reports the eval probe of zod as a violation
  // even though zod catches the error, so the probe must never run.
  it("builds and parses an object schema without making a function from a string", () => {
    const makeFunction = vi.spyOn(globalThis, "Function");

    const schema = z.object({ login: z.string(), remember: z.boolean() });

    expect(schema.parse({ login: "owner", remember: true })).toEqual({ login: "owner", remember: true });
    expect(schema.safeParse({ login: 1 }).success).toBe(false);
    expect(makeFunction).not.toHaveBeenCalled();
  });
});
