// @vitest-environment node
import { existsSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { ESLint } from "eslint";
import { afterAll, beforeAll, describe, expect, it } from "vitest";

// These tests run the real eslint.config.js on code snippets linted under chosen file paths.
const webRoot = fileURLToPath(new URL("../..", import.meta.url));

// Typed linting needs a TypeScript project for every linted path. A path that exists on disk is in
// the tsconfig.json project, and ESLint lints the snippet in place of its contents. A path that does
// not exist gets the default project, built from tsconfig.json. typescript-eslint rejects a path
// that is both, so only the missing ones are listed.
const LINTED_PATHS = [
  "src/features/auth/x.ts",
  "src/features/auth/x.tsx",
  "src/features/settings/x.ts",
  "src/shared/api/x.ts",
  "src/shared/money/format.ts",
  "src/shared/ui/primitives/dialog.tsx",
];
const VIRTUAL_FILES = LINTED_PATHS.filter((file) => !existsSync(path.join(webRoot, file)));

// import/no-restricted-paths reports an import only when it resolves, so the imported files must
// exist while the tests run. Each one is created here and removed afterwards, with any folder the
// test had to create for it.
const IMPORT_TARGETS = ["src/features/settings/components/y.ts", "src/shared/ui/primitives/y.tsx"];
const createdPaths: string[] = [];

const eslint = new ESLint({
  cwd: webRoot,
  overrideConfig: {
    languageOptions: {
      parserOptions: {
        projectService: { allowDefaultProject: VIRTUAL_FILES, defaultProject: "tsconfig.json" },
      },
    },
  },
});

interface LintOutcome {
  ruleIds: (string | null)[];
  fatal: string[];
}

async function lint(code: string, filePath: string): Promise<LintOutcome> {
  const [result] = await eslint.lintText(code, { filePath, warnIgnored: true });
  if (result === undefined) {
    throw new Error(`ESLint returned no result for ${filePath}`);
  }
  return {
    ruleIds: result.messages.map((m) => m.ruleId),
    fatal: result.messages.filter((m) => m.fatal === true).map((m) => m.message),
  };
}

beforeAll(() => {
  for (const target of IMPORT_TARGETS) {
    const file = path.join(webRoot, target);
    const firstCreatedDir = mkdirSync(path.dirname(file), { recursive: true });
    // "wx" fails if the file already exists, so the test never overwrites or deletes real code.
    writeFileSync(file, "export const x = 1;\n", { flag: "wx" });
    createdPaths.push(firstCreatedDir ?? file);
  }
});

afterAll(() => {
  for (const created of createdPaths.reverse()) {
    rmSync(created, { recursive: true, force: true });
  }
});

describe("web ESLint rules", () => {
  it.each([
    // SR-23: no Web Storage, IndexedDB, or Cache Storage.
    ["src/features/auth/x.ts", "localStorage.setItem('a','b')", "no-restricted-globals"],
    ["src/features/auth/x.ts", "sessionStorage.clear()", "no-restricted-globals"],
    ["src/features/auth/x.ts", "indexedDB.open('a')", "no-restricted-globals"],
    ["src/features/auth/x.ts", "void caches.open('a')", "no-restricted-globals"],
    ["src/features/auth/x.ts", "window.localStorage.getItem('a')", "no-restricted-properties"],
    ["src/features/auth/x.ts", "globalThis.sessionStorage.clear()", "no-restricted-properties"],
    ["src/features/auth/x.ts", "window.indexedDB.open('a')", "no-restricted-properties"],
    ["src/features/auth/x.ts", "void self.caches.open('a')", "no-restricted-properties"],
    // SR-22: untrusted text renders as text.
    [
      "src/features/auth/x.tsx",
      "export const A = () => <div dangerouslySetInnerHTML={{__html: ''}} />",
      "react/no-danger",
    ],
    // DS-19: only shared/ui imports the UI libraries.
    ["src/features/auth/x.tsx", "import * as D from '@radix-ui/react-dialog'", "no-restricted-imports"],
    ["src/features/auth/x.tsx", "import { Dialog } from 'radix-ui'", "no-restricted-imports"],
    ["src/features/auth/x.tsx", "import { LineChart } from 'recharts'", "no-restricted-imports"],
    ["src/features/auth/x.tsx", "import { Command } from 'cmdk'", "no-restricted-imports"],
    ["src/features/auth/x.tsx", "import { Drawer } from 'vaul'", "no-restricted-imports"],
    ["src/features/auth/x.tsx", "import { toast } from 'sonner'", "no-restricted-imports"],
    ["src/features/auth/x.tsx", "import { DayPicker } from 'react-day-picker'", "no-restricted-imports"],
    // DS-09: money is formatted only in shared/money.
    ["src/features/auth/x.ts", "new Intl.NumberFormat('en').format(1)", "no-restricted-syntax"],
    ["src/features/auth/x.ts", "export const s = (1.5).toFixed(2)", "no-restricted-syntax"],
    ["src/features/auth/x.ts", "export const s = new Date().toLocaleString()", "no-restricted-syntax"],
    // Boundaries: a feature never imports another feature. shared imports no feature or route.
    [
      "src/features/auth/x.ts",
      "import { x } from '../../features/settings/components/y'",
      "import/no-restricted-paths",
    ],
    ["src/features/auth/x.ts", "import { x } from '@/features/settings/components/y'", "import/no-restricted-paths"],
    ["src/shared/api/x.ts", "import { x } from '@/features/settings/components/y'", "import/no-restricted-paths"],
    ["src/shared/api/x.ts", "import { rootRoute } from '@/routes/root'", "import/no-restricted-paths"],
    // DS-19: a feature imports UI only from the shared/ui index.
    ["src/features/auth/x.tsx", "import { x } from '@/shared/ui/primitives/y'", "import/no-restricted-paths"],
    // The shared rule sets run: typed typescript-eslint, jsx-a11y, and react-hooks.
    ["src/features/auth/x.ts", "export const f = (a: string) => a as string;", "@typescript-eslint/no-unnecessary-type-assertion"],
    ["src/features/auth/x.tsx", "export const A = () => <img src='a.png' />", "jsx-a11y/alt-text"],
    [
      "src/features/auth/x.tsx",
      "import { useState } from 'react';\nexport function useX(on: boolean) { if (on) { useState(0); } }",
      "react-hooks/rules-of-hooks",
    ],
  ])("%s rejects %s", async (filePath, code, ruleId) => {
    const outcome = await lint(code, filePath);
    expect(outcome.fatal).toEqual([]);
    expect(outcome.ruleIds).toContain(ruleId);
  });

  it.each([
    [
      "src/shared/ui/primitives/dialog.tsx",
      "import * as D from '@radix-ui/react-dialog'",
      "no-restricted-imports",
    ],
    ["src/shared/money/format.ts", "export const f = new Intl.NumberFormat('en').format(1)", "no-restricted-syntax"],
    ["src/features/settings/x.ts", "import { x } from './components/y'", "import/no-restricted-paths"],
  ])("%s allows %s", async (filePath, code, ruleId) => {
    const outcome = await lint(code, filePath);
    expect(outcome.fatal).toEqual([]);
    expect(outcome.ruleIds).not.toContain(ruleId);
  });
});
