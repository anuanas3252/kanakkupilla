import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// DESIGN 16 and 17: a token change that breaks a contrast threshold fails here. Every value
// comes from theme.css, so this file holds no colour literal (DS-02). The file is read from
// disk because Vitest empties CSS imports, even with ?raw.

type Rgb = readonly [number, number, number];

const theme = readFileSync(path.join(import.meta.dirname, "theme.css"), "utf8");

const HEX_TOKEN = /^\s*--([a-z0-9-]+):\s*#([0-9a-f]{6});/gmu;
const WASH_TOKEN = /--ember-wash:\s*rgb\(\s*(\d+)\s+(\d+)\s+(\d+)\s*\/\s*([\d.]+)\s*\);/u;
const WHITE: Rgb = [255, 255, 255];

function parseHexTokens(css: string): Map<string, Rgb> {
  const tokens = new Map<string, Rgb>();
  for (const [, name, hex] of css.matchAll(HEX_TOKEN)) {
    if (name === undefined || hex === undefined) {
      continue;
    }
    tokens.set(name, [
      Number.parseInt(hex.slice(0, 2), 16),
      Number.parseInt(hex.slice(2, 4), 16),
      Number.parseInt(hex.slice(4, 6), 16),
    ]);
  }
  return tokens;
}

const TOKENS = parseHexTokens(theme);

function color(name: string): Rgb {
  const value = TOKENS.get(name);
  if (value === undefined) {
    throw new Error(`theme.css has no #rrggbb token --${name}`);
  }
  return value;
}

// ember-wash is the ember colour at 12% alpha. A reader sees it laid over a surface.
function emberWashOver(surface: Rgb): Rgb {
  const match = WASH_TOKEN.exec(theme);
  if (match === null) {
    throw new Error("theme.css has no --ember-wash token in the form R G B / alpha");
  }
  const alpha = Number(match[4]);
  const channel = (washValue: string | undefined, surfaceValue: number): number =>
    Number(washValue) * alpha + surfaceValue * (1 - alpha);
  return [channel(match[1], surface[0]), channel(match[2], surface[1]), channel(match[3], surface[2])];
}

// WCAG 2.x relative luminance and contrast ratio.
function luminance(rgb: Rgb): number {
  const [red, green, blue] = rgb.map((channel) => {
    const value = channel / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * (red ?? 0) + 0.7152 * (green ?? 0) + 0.0722 * (blue ?? 0);
}

function contrast(a: Rgb, b: Rgb): number {
  const first = luminance(a);
  const second = luminance(b);
  return (Math.max(first, second) + 0.05) / (Math.min(first, second) + 0.05);
}

function round2(value: number): number {
  return Math.round(value * 100) / 100;
}

const SURFACES = ["background", "card", "popover", "surface-3"] as const;
const AA_TEXT = 4.5;
const AA_NON_TEXT = 3;

describe("theme.css contrast (DESIGN 17)", () => {
  it("parses the tokens it checks", () => {
    for (const name of [...SURFACES, "foreground", "ember", "on-ember", "input", "chart-4"]) {
      expect(TOKENS.has(name), name).toBe(true);
    }
  });

  it("computes ratios the way the validation record does", () => {
    expect(round2(contrast(color("foreground"), color("background")))).toBe(17.69);
    expect(round2(contrast(color("ember"), color("card")))).toBe(5.9);
    expect(round2(contrast(WHITE, color("ember")))).toBe(3.12);
  });

  describe.each(["foreground", "muted-foreground", "subtle-foreground", "ember"])("%s text", (token) => {
    it.each(SURFACES)(`reaches ${String(AA_TEXT)}:1 on %s`, (surface) => {
      expect(contrast(color(token), color(surface))).toBeGreaterThanOrEqual(AA_TEXT);
    });
  });

  describe("input border", () => {
    it.each(SURFACES)(`reaches ${String(AA_NON_TEXT)}:1 on %s`, (surface) => {
      expect(contrast(color("input"), color(surface))).toBeGreaterThanOrEqual(AA_NON_TEXT);
    });
  });

  describe("on-ember text", () => {
    it.each(["ember", "ember-hover", "ember-pressed"])(`reaches ${String(AA_TEXT)}:1 on %s`, (fill) => {
      expect(contrast(color("on-ember"), color(fill))).toBeGreaterThanOrEqual(AA_TEXT);
    });
  });

  describe("primary-foreground text", () => {
    it.each(["primary", "primary-hover", "primary-pressed"])(`reaches ${String(AA_TEXT)}:1 on %s`, (fill) => {
      expect(contrast(color("primary-foreground"), color(fill))).toBeGreaterThanOrEqual(AA_TEXT);
    });
  });

  it(`chart-4 on card reaches ${String(AA_NON_TEXT)}:1`, () => {
    expect(contrast(color("chart-4"), color("card"))).toBeGreaterThanOrEqual(AA_NON_TEXT);
  });

  it(`ember text on ember-wash over card reaches ${String(AA_TEXT)}:1`, () => {
    expect(contrast(color("ember"), emberWashOver(color("card")))).toBeGreaterThanOrEqual(AA_TEXT);
  });

  it(`white on ember stays below ${String(AA_TEXT)}:1, so the pairing stays forbidden (DS-06)`, () => {
    expect(contrast(WHITE, color("ember"))).toBeLessThan(AA_TEXT);
  });
});
