import { describe, expect, it } from "vitest";
import { cn } from "./cn";

describe("cn", () => {
  it("joins class names and drops falsy values", () => {
    expect(cn("a", false, undefined, null, ["b", { c: true, d: false }])).toBe("a b c");
  });

  it("lets the later utility win a conflict", () => {
    expect(cn("p-2", "p-4")).toBe("p-4");
    expect(cn("bg-primary", "bg-ember")).toBe("bg-ember");
  });

  it("keeps a type token next to a colour token, because they set different properties", () => {
    expect(cn("text-caption", "text-muted-foreground")).toBe("text-caption text-muted-foreground");
    expect(cn("text-muted-foreground", "text-label")).toBe("text-muted-foreground text-label");
  });

  it("lets the later type token win over an earlier one", () => {
    expect(cn("text-body", "text-title")).toBe("text-title");
  });
});
