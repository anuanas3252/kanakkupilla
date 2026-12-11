import { describe, expect, it } from "vitest";
import { passwordLength } from "./passwordLength";

// U+1F600 is one code point and two UTF-16 units. The server counts code points after NFKC.
const EMOJI = String.fromCodePoint(0x1f600);
// U+FB01 (a ligature) becomes the two letters "fi" under NFKC.
const LIGATURE = "\uFB01";
// U+1D400 (mathematical bold capital A) is astral, and NFKC turns it into "A".
const MATH_BOLD_A = String.fromCodePoint(0x1d400);

describe("passwordLength", () => {
  it("counts code points, not UTF-16 units", () => {
    expect(EMOJI.length).toBe(2);
    expect(passwordLength(EMOJI)).toBe(1);
    expect(passwordLength(EMOJI.repeat(600))).toBe(600);
  });

  it("counts after NFKC, as the server does", () => {
    expect(passwordLength(LIGATURE)).toBe(2);
    expect(passwordLength(MATH_BOLD_A.repeat(3))).toBe(3);
    // "e" followed by a combining acute accent composes to one code point.
    expect(passwordLength("e\u0301")).toBe(1);
  });

  it("never trims", () => {
    expect(passwordLength("  ")).toBe(2);
    expect(passwordLength(" x ")).toBe(3);
  });

  it("counts an empty password as 0", () => {
    expect(passwordLength("")).toBe(0);
  });
});
