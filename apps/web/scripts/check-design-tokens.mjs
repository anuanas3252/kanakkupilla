// Fails when web source holds a raw colour or a dark variant (DESIGN 16, DS-01 and DS-02).
// Usage: node apps/web/scripts/check-design-tokens.mjs [directory]
// It scans the .ts, .tsx and .css files under the directory (default: apps/web/src), except
// shared/ui/theme.css, the one file that defines colours. It prints file:line: match for each
// offending line and exits 1. Make lint runs it.

import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { findViolations } from "./design-token-rules.mjs";

const SCANNED = /\.(?:ts|tsx|css)$/u;
const THEME = "shared/ui/theme.css";

const root = path.resolve(process.argv[2] ?? path.join(import.meta.dirname, "../src"));

let count = 0;
for (const entry of readdirSync(root, { recursive: true, withFileTypes: true })) {
  if (!entry.isFile() || !SCANNED.test(entry.name)) {
    continue;
  }
  const file = path.join(entry.parentPath, entry.name);
  if (path.relative(root, file).split(path.sep).join("/") === THEME) {
    continue;
  }
  for (const { line, match } of findViolations(readFileSync(file, "utf8"))) {
    console.error(`${path.relative(process.cwd(), file)}:${String(line)}: ${match}`);
    count += 1;
  }
}

if (count > 0) {
  console.error(
    `${String(count)} raw colour or dark variant found. Use the tokens from src/shared/ui/theme.css (DS-01, DS-02).`,
  );
  process.exitCode = 1;
}
