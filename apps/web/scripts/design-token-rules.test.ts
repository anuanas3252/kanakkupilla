import { describe, expect, it } from "vitest";
import { findViolations } from "./design-token-rules.mjs";

describe("findViolations", () => {
  it("flags a raw hex colour", () => {
    expect(findViolations("color: #FF5A1F")).toEqual([{ line: 1, match: "#FF5A1F" }]);
  });

  it.each(["#abc", "#abcd", "#aabbcc", "#aabbccdd"])("flags the hex form %s", (hex) => {
    expect(findViolations(`fill: ${hex};`)).toHaveLength(1);
  });

  it("does not flag text that only looks like a hex colour", () => {
    expect(findViolations("a #12 b #12345 c #1234567 d #xyz123")).toEqual([]);
  });

  it.each(["rgb(0 0 0)", "rgba(0, 0, 0, 0.5)", "hsl(0 0% 0%)", "hsla(0, 0%, 0%, 0.5)", "oklch(0.5 0.1 30)"])(
    "flags the colour function %s",
    (value) => {
      expect(findViolations(`background: ${value};`)).toHaveLength(1);
    },
  );

  it("flags an arbitrary colour class", () => {
    expect(findViolations('<div className="bg-[#000]" />')).toHaveLength(1);
  });

  it.each(["bg", "text", "border", "fill", "stroke", "ring", "from", "via", "to"])(
    "flags the arbitrary colour prefix %s-[#",
    (prefix) => {
      expect(findViolations(`${prefix}-[#zzz]`)).toHaveLength(1);
    },
  );

  it("flags a dark variant", () => {
    expect(findViolations('"dark:bg-card"')).toHaveLength(1);
  });

  it("flags a colour-scheme media query", () => {
    expect(findViolations("@media (prefers-color-scheme: light) {")).toHaveLength(1);
  });

  it("accepts token references and token classes", () => {
    expect(findViolations("color: var(--ember);")).toEqual([]);
    expect(findViolations('<div className="bg-card text-foreground border-border" />')).toEqual([]);
    expect(findViolations("color-scheme: dark;")).toEqual([]);
  });

  it("returns one entry per offending line, even when a line matches two patterns", () => {
    expect(findViolations('"bg-[#000]"')).toHaveLength(1);
    expect(findViolations('"dark:bg-[#000]" // rgb(0 0 0)')).toHaveLength(1);
  });

  it("reports the line number, counted from 1, and the first match on the line", () => {
    const source = ["const a = 1;", "", 'const b = "#fff"; // rgb(1 2 3)', "ok", "dark:x"].join("\n");
    expect(findViolations(source)).toEqual([
      { line: 3, match: "#fff" },
      { line: 5, match: "dark:" },
    ]);
  });

  it("counts lines in CRLF sources the same way", () => {
    expect(findViolations("a\r\nb\r\ncolor: #fff")).toEqual([{ line: 3, match: "#fff" }]);
  });

  it("finds nothing in an empty source", () => {
    expect(findViolations("")).toEqual([]);
  });
});
