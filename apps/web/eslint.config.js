import { readdirSync } from "node:fs";
import path from "node:path";
import js from "@eslint/js";
import { defineConfig, globalIgnores } from "eslint/config";
import { createTypeScriptImportResolver } from "eslint-import-resolver-typescript";
import importX from "eslint-plugin-import-x";
import jsxA11y from "eslint-plugin-jsx-a11y";
import react from "eslint-plugin-react";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";
import tseslint from "typescript-eslint";

// Every path below is anchored here, so the rules hold whatever directory ESLint runs from.
const root = import.meta.dirname;

// SR-23 and FRE-06: nothing goes into browser storage.
const STORAGE_APIS = ["localStorage", "sessionStorage", "indexedDB", "caches"];
const STORAGE_MESSAGE =
  "Browser storage is not allowed. Keep server data in TanStack Query and UI state in memory (SR-23, FRE-06).";

// FRE-06: the TanStack Query cache is never persisted. No folder is exempt.
const QUERY_PERSISTERS = /^@tanstack\/[^/]*persist/u;
const QUERY_PERSISTER_MESSAGE = "The TanStack Query cache is never persisted (FRE-06).";

// SR-22: untrusted text renders as text. react/no-danger sees only the JSX attribute, so the
// selectors below also catch the prop in an object, such as createElement props or a spread.
const DANGER_MESSAGE = "dangerouslySetInnerHTML is not allowed. Render untrusted text as text (SR-22).";

// DS-19: only src/shared/ui imports the UI libraries.
const UI_LIBRARIES = /^(?:@radix-ui\/|(?:radix-ui|recharts|cmdk|vaul|sonner|react-day-picker)(?:\/|$))/u;
const UI_LIBRARY_MESSAGE = "Import UI components from @/shared/ui. Only src/shared/ui uses the UI libraries (DS-19).";

// DS-09 and DS-21: money and numbers are formatted only in src/shared/money.
const FORMAT_MESSAGE = "Format money and numbers only through src/shared/money (DS-09, DS-21).";

// The restriction rules for src/. ESLint replaces a rule's options as a whole in a later config
// entry, so each exempt folder gets the full set built here, minus only its own exemption.
function restrictions({ allowUiLibraries = false, allowFormatting = false } = {}) {
  const importPatterns = [{ regex: QUERY_PERSISTERS.source, caseSensitive: true, message: QUERY_PERSISTER_MESSAGE }];
  const syntax = [
    { selector: "Property[key.name='dangerouslySetInnerHTML']", message: DANGER_MESSAGE },
    { selector: "Property[key.value='dangerouslySetInnerHTML']", message: DANGER_MESSAGE },
    { selector: `ImportExpression[source.value=/${QUERY_PERSISTERS.source}/]`, message: QUERY_PERSISTER_MESSAGE },
  ];
  const properties = [
    ...STORAGE_APIS.map((property) => ({ property, message: STORAGE_MESSAGE })),
    { property: "dangerouslySetInnerHTML", message: DANGER_MESSAGE },
  ];
  if (!allowUiLibraries) {
    importPatterns.push({ regex: UI_LIBRARIES.source, caseSensitive: true, message: UI_LIBRARY_MESSAGE });
    syntax.push({ selector: `ImportExpression[source.value=/${UI_LIBRARIES.source}/]`, message: UI_LIBRARY_MESSAGE });
  }
  if (!allowFormatting) {
    syntax.push(
      { selector: "MemberExpression[object.name='Intl'][property.name='NumberFormat']", message: FORMAT_MESSAGE },
      { selector: "MemberExpression[property.name=/^(?:toLocaleString|toFixed)$/]", message: FORMAT_MESSAGE },
      {
        selector: ":matches(VariableDeclarator[init.name='Intl'], AssignmentExpression[right.name='Intl']) > ObjectPattern > Property[key.name='NumberFormat']",
        message: FORMAT_MESSAGE,
      },
    );
    properties.push({ object: "Intl", property: "NumberFormat", message: FORMAT_MESSAGE });
  }
  return {
    "no-restricted-imports": ["error", { patterns: importPatterns }],
    "no-restricted-syntax": ["error", ...syntax],
    "no-restricted-properties": ["error", ...properties],
  };
}

// Web source under src/ is TypeScript. A JavaScript file there would miss the typed rules.
const kanakku = {
  rules: {
    "typescript-only": {
      meta: {
        type: "problem",
        docs: { description: "Report JavaScript files under src/." },
        schema: [],
        messages: {
          javascript: "Web source under src/ is TypeScript. Rename this file to .ts or .tsx.",
        },
      },
      create(context) {
        return {
          Program(node) {
            context.report({ node, messageId: "javascript" });
          },
        };
      },
    },
  },
};

// ARCHITECTURE 10.2 names the feature folders. Folders that already exist are added, so a new
// feature is fenced in even before it joins this list.
const PLANNED_FEATURES = [
  "assistant",
  "auth",
  "debt",
  "documents",
  "imports",
  "ledger",
  "notifications",
  "planning",
  "reports",
  "settings",
  "today",
  "transactions",
];

function existingFeatures() {
  try {
    return readdirSync(path.join(root, "src/features"), { withFileTypes: true })
      .filter((entry) => entry.isDirectory())
      .map((entry) => entry.name);
  } catch (error) {
    if (error instanceof Error && "code" in error && error.code === "ENOENT") {
      return [];
    }
    throw error;
  }
}

const features = [...new Set([...PLANNED_FEATURES, ...existingFeatures()])].sort();

const boundaryZones = [
  ...features.map((feature) => ({
    target: `src/features/${feature}`,
    from: "src/features",
    except: [`./${feature}`],
    message: "A feature never imports another feature. Move shared code to src/shared (ARCHITECTURE 10.2).",
  })),
  {
    target: "src/features",
    from: "src/shared/ui",
    except: ["./index.ts"],
    message: "Features import UI only from the @/shared/ui index (DS-19).",
  },
  {
    target: "src/shared",
    from: ["src/features", "src/routes"],
    message: "src/shared never imports features or routes.",
  },
];

export default defineConfig([
  globalIgnores(["dist/", "coverage/"]),
  js.configs.recommended,
  {
    files: ["**/*.{js,mjs,cjs}"],
    languageOptions: { globals: globals.node },
  },
  {
    files: ["**/*.{ts,tsx,mts,cts}"],
    extends: [tseslint.configs.strictTypeChecked],
    languageOptions: {
      parserOptions: {
        projectService: true,
        tsconfigRootDir: root,
      },
    },
  },
  {
    files: ["src/**/*.{ts,tsx,mts,cts}"],
    extends: [reactHooks.configs.flat.recommended, jsxA11y.flatConfigs.recommended],
    plugins: { react, import: importX },
    languageOptions: { globals: globals.browser },
    settings: {
      "import-x/resolver-next": [createTypeScriptImportResolver({ project: path.join(root, "tsconfig.json") })],
    },
    rules: {
      // SR-22: untrusted text renders as text.
      "react/no-danger": "error",
      "no-restricted-globals": ["error", ...STORAGE_APIS.map((name) => ({ name, message: STORAGE_MESSAGE }))],
      ...restrictions(),
      "import/no-restricted-paths": ["error", { basePath: root, zones: boundaryZones }],
    },
  },
  {
    files: ["src/shared/ui/**/*.{ts,tsx,mts,cts}"],
    rules: restrictions({ allowUiLibraries: true }),
  },
  {
    files: ["src/shared/money/**/*.{ts,tsx,mts,cts}"],
    rules: restrictions({ allowFormatting: true }),
  },
  {
    files: ["src/**/*.{js,jsx,mjs,cjs}"],
    plugins: { kanakku },
    languageOptions: { parserOptions: { ecmaFeatures: { jsx: true } } },
    rules: { "kanakku/typescript-only": "error" },
  },
]);
