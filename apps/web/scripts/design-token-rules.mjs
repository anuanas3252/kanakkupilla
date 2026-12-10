// The raw-colour and dark-variant rules (DESIGN 16, DS-01 and DS-02). Colour values appear only
// in src/shared/ui/theme.css. Everything else uses tokens, so this module finds what does not.
// It is pure: it reads no file and prints nothing. check-design-tokens.mjs applies it.

/** @type {readonly RegExp[]} */
const PATTERNS = [
  // A hex colour: #rgb, #rgba, #rrggbb or #rrggbbaa.
  /#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})\b/u,
  // A colour function.
  /rgba?\(/u,
  /hsla?\(/u,
  /oklch\(/u,
  // An arbitrary colour class, such as bg-[#000]. It also catches values the hex pattern misses.
  /\b(?:bg|text|border|fill|stroke|ring|from|via|to)-\[#/u,
  // DS-01: the app is dark only.
  /\bdark:/u,
  /prefers-color-scheme/u,
];

/**
 * Finds the lines of a source file that break the colour rules. A line yields one entry, even
 * when it matches several patterns. The entry names the leftmost match on the line.
 *
 * @param {string} source
 * @returns {Array<{ line: number; match: string }>}
 */
export function findViolations(source) {
  /** @type {Array<{ line: number; match: string }>} */
  const violations = [];
  source.split(/\r?\n/u).forEach((text, index) => {
    /** @type {RegExpExecArray | undefined} */
    let first;
    for (const pattern of PATTERNS) {
      const found = pattern.exec(text);
      if (found !== null && (first === undefined || found.index < first.index)) {
        first = found;
      }
    }
    if (first !== undefined) {
      violations.push({ line: index + 1, match: first[0] });
    }
  });
  return violations;
}
