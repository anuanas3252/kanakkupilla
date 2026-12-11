// The global setup of the `stack` project: creates the owner of the fresh e2e stack with the admin
// CLI (`kanakku-cli create-owner --password-stdin --output json`, as `make create-owner` runs it)
// and keeps the throwaway credentials for the tests (stack.ts). It is a setup project, not
// `globalSetup`, so the `design` project runs without the stack.
//
// It runs only the Compose command that `make test-e2e` passes in KANAKKU_E2E_COMPOSE, and only
// when that command names the kanakku-e2e project, so it can never reach another project.
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import path from "node:path";
import { test as setup } from "@playwright/test";
import { z } from "zod";
import { writeOwnerState } from "./stack";

const REPO_ROOT = path.resolve(import.meta.dirname, "../../..");
const PROJECT_PREFIX = ["docker", "compose", "-p", "kanakku-e2e"];
const OWNER_LOGIN = "e2e-owner";

// The JSON of create-owner: exactly these five keys (ruling T16).
const created = z.strictObject({
  owner_id: z.uuid(),
  login: z.literal(OWNER_LOGIN),
  totp_secret: z.string().regex(/^[A-Z2-7]+$/u),
  provisioning_uri: z.string().startsWith("otpauth://totp/"),
  recovery_codes: z.array(z.string().regex(/^[a-z2-7]{4}-[a-z2-7]{4}-[a-z2-7]{4}$/u)).length(10),
});

function composeCommand(): string[] {
  const words = (process.env.KANAKKU_E2E_COMPOSE ?? "").split(" ").filter((word) => word !== "");
  if (PROJECT_PREFIX.some((word, index) => words[index] !== word)) {
    throw new Error(
      "KANAKKU_E2E_COMPOSE must be a `docker compose -p kanakku-e2e ...` command. Run the stack tests with make test-e2e.",
    );
  }
  return words;
}

// Runs a command with `input` on its standard input and returns its standard output. A failure
// names the exit status and the standard error, never the output, which holds the secrets.
function run(command: string[], input: string): Promise<string> {
  const [file, ...args] = command;
  if (file === undefined) {
    return Promise.reject(new Error("no command"));
  }
  return new Promise((resolve, reject) => {
    const child = spawn(file, args, { cwd: REPO_ROOT, stdio: ["pipe", "pipe", "pipe"] });
    const stdout: Buffer[] = [];
    const stderr: Buffer[] = [];
    child.stdout.on("data", (chunk: Buffer) => stdout.push(chunk));
    child.stderr.on("data", (chunk: Buffer) => stderr.push(chunk));
    child.on("error", reject);
    child.on("close", (status) => {
      if (status === 0) {
        resolve(Buffer.concat(stdout).toString("utf8"));
      } else {
        const message = Buffer.concat(stderr).toString("utf8").trim();
        reject(new Error(`create-owner failed with status ${String(status)}: ${message}`));
      }
    });
    child.stdin.end(input);
  });
}

setup("create the owner of the e2e stack", async () => {
  setup.setTimeout(120_000);
  const password = randomBytes(24).toString("base64url");
  const output = await run(
    [
      ...composeCommand(),
      ...["run", "--rm", "-T", "migrate", "kanakku-cli", "create-owner"],
      ...["--login", OWNER_LOGIN, "--password-stdin", "--output", "json"],
    ],
    `${password}\n`,
  );
  let parsed: unknown;
  try {
    parsed = JSON.parse(output);
  } catch {
    throw new Error("create-owner did not print JSON.");
  }
  const result = created.safeParse(parsed);
  if (!result.success) {
    // The issue paths only: the values are secrets.
    const paths = result.error.issues.map((issue) => issue.path.join(".") || "(root)");
    throw new Error(`create-owner printed unexpected JSON at: ${paths.join(", ")}`);
  }
  writeOwnerState({
    login: result.data.login,
    password,
    totpSecret: result.data.totp_secret,
    recoveryCodes: result.data.recovery_codes,
    lastTotpStep: null,
    usedRecoveryCodes: 0,
  });
});
