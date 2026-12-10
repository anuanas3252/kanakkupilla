import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

const SCRIPT = path.join(import.meta.dirname, "check-design-tokens.mjs");

let root: string;

beforeEach(() => {
  root = mkdtempSync(path.join(tmpdir(), "design-tokens-"));
});

afterEach(() => {
  rmSync(root, { recursive: true, force: true });
});

function write(relative: string, content: string): void {
  const file = path.join(root, relative);
  mkdirSync(path.dirname(file), { recursive: true });
  writeFileSync(file, content);
}

function run(...args: string[]) {
  return spawnSync(process.execPath, [SCRIPT, ...args], { encoding: "utf8", cwd: root });
}

describe("check-design-tokens", () => {
  it("exits 0 when no file holds a raw colour", () => {
    write("features/a.tsx", 'export const a = <div className="bg-card" />;\n');
    write("shared/ui/theme.css", ":root { --ember: #ff5a1f; }\n");
    const result = run(root);
    expect(result.status).toBe(0);
    expect(result.stderr).toBe("");
  });

  it("exits 1 and prints file:line: match for each offending line", () => {
    write("features/a.tsx", 'const a = 1;\nexport const b = "bg-[#000]";\n');
    write("features/b.css", "a {\n  color: rgb(0 0 0);\n}\n");
    write("features/c.ts", 'export const c = "dark:bg-card";\n');
    const result = run(root);
    expect(result.status).toBe(1);
    expect(result.stderr).toContain("features/a.tsx:2: bg-[#");
    expect(result.stderr).toContain("features/b.css:2: rgb(");
    expect(result.stderr).toContain("features/c.ts:1: dark:");
  });

  it("skips theme.css only at shared/ui/theme.css", () => {
    write("shared/ui/theme.css", ":root { --ember: #ff5a1f; }\n");
    write("features/theme.css", ":root { --ember: #ff5a1f; }\n");
    const result = run(root);
    expect(result.status).toBe(1);
    expect(result.stderr).toContain("features/theme.css:1:");
    expect(result.stderr).not.toContain("shared/ui/theme.css:");
  });

  it("scans only ts, tsx and css files", () => {
    write("notes.md", "#ff5a1f\n");
    write("data.json", '{"color": "#ff5a1f"}\n');
    expect(run(root).status).toBe(0);
  });

  it("passes on the real web source", () => {
    const result = spawnSync(process.execPath, [SCRIPT], { encoding: "utf8" });
    expect(result.stderr).toBe("");
    expect(result.status).toBe(0);
  });
});
