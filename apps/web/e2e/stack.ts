// The end-to-end stack that `make test-e2e` starts (infra/compose/compose.e2e.yaml), and the owner
// that the `stack-setup` project creates on it. Plain Node and otpauth, no Playwright test API, so
// playwright.config.ts can import it too.
//
// The owner's credentials live in e2e/.state/owner.json (ignored by Git, mode 0600) for the length
// of one run. They are throwaway: the owner exists only in the stack, and `make test-e2e` removes
// the stack and its volumes afterwards. The teardown project deletes the file. Never print them.
import { mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { Secret, TOTP } from "otpauth";

export const STACK_HOST = "e2e.kanakku.localhost";
export const STACK_ORIGIN = `https://${STACK_HOST}:9443`;
// Plain HTTP, published only for the redirect test (SEC-02).
export const STACK_HTTP_ORIGIN = `http://${STACK_HOST}:9080`;
// The Vite dev server of the `design` project. It serves /_design, which production lacks.
export const DESIGN_ORIGIN = "http://127.0.0.1:5173";

export const SESSION_COOKIE = "__Host-kp_session";

// Global Constraints, "Caddy headers", character for character. The tests compare the served
// headers with this copy, not with the Caddyfile, so a change on either side shows.
export const SECURITY_HEADERS: Readonly<Record<string, string>> = {
  "content-security-policy":
    "default-src 'self'; script-src 'self'; connect-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
  "referrer-policy": "no-referrer",
  "permissions-policy": "microphone=(self), camera=(self), geolocation=()",
  "strict-transport-security": "max-age=31536000",
  "x-content-type-options": "nosniff",
};

export interface OwnerState {
  login: string;
  password: string;
  totpSecret: string;
  recoveryCodes: string[];
  // The last TOTP step a test used. The API takes a step once, and only above the last one used.
  lastTotpStep: number | null;
  // How many of `recoveryCodes` tests have used, in order. Each works once.
  usedRecoveryCodes: number;
}

const STATE_DIR = path.join(import.meta.dirname, ".state");
const STATE_FILE = path.join(STATE_DIR, "owner.json");

export function writeOwnerState(state: OwnerState): void {
  mkdirSync(STATE_DIR, { recursive: true, mode: 0o700 });
  // Written whole, then renamed, so a reader never sees half a file.
  const next = `${STATE_FILE}.next`;
  writeFileSync(next, JSON.stringify(state), { mode: 0o600 });
  renameSync(next, STATE_FILE);
}

export function readOwnerState(): OwnerState {
  let text: string;
  try {
    text = readFileSync(STATE_FILE, "utf8");
  } catch {
    throw new Error("No e2e owner: the stack-setup project creates it. Run the stack tests with make test-e2e.");
  }
  return JSON.parse(text) as OwnerState;
}

export function removeOwnerState(): void {
  rmSync(STATE_DIR, { recursive: true, force: true });
}

// TOTP (Global Constraints): SHA-1, 6 digits, 30 second steps. The API accepts the steps t - 1, t
// and t + 1 of its own clock, and each step only once and only above the last step used. So the
// tests share one supply of steps: each code comes from the earliest step that no test has used
// and that stays accepted until the code reaches the API. When the run has used every step the API
// accepts now, the next code waits for the clock to reach the step after (never a fixed sleep).
// The specs use recovery codes where the factor does not matter; even so, a run of the suite waits
// for a step a few times, up to about 30 seconds each.
const STEP_MS = 30_000;
// A difference between this clock and the stack's that the choice of step tolerates.
const SKEW_MS = 2_000;
// The longest a test takes from asking for a code to the API checking it.
const REACH_MS = 10_000;

function totpOf(secret: string): TOTP {
  return new TOTP({ secret: Secret.fromBase32(secret), algorithm: "SHA1", digits: 6, period: STEP_MS / 1000 });
}

export interface TotpCode {
  code: string;
  // How long the code waited for its step, in milliseconds. Usually 0.
  waitedMs: number;
}

export async function nextTotpCode(): Promise<TotpCode> {
  const state = readOwnerState();
  const now = Date.now();
  // The API accepts step s while its clock is in s - 1, s or s + 1. The earliest step that it
  // still accepts when the code arrives, with the skew allowed for:
  const earliest = Math.floor((now + REACH_MS + SKEW_MS) / STEP_MS) - 1;
  const step = Math.max(earliest, (state.lastTotpStep ?? earliest - 1) + 1);
  // The API starts to accept the step when its clock enters step - 1.
  const waitedMs = Math.max(0, (step - 1) * STEP_MS + SKEW_MS - now);
  writeOwnerState({ ...state, lastTotpStep: step });
  if (waitedMs > 0) {
    await delay(waitedMs);
  }
  return { code: totpOf(state.totpSecret).generate({ timestamp: step * STEP_MS }), waitedMs };
}

// A code that no step near now gives, so the API refuses it whatever the skew.
export function wrongTotpCode(): string {
  const totp = totpOf(readOwnerState().totpSecret);
  const now = Date.now();
  const near = new Set([-2, -1, 0, 1, 2].map((offset) => totp.generate({ timestamp: now + offset * STEP_MS })));
  for (let candidate = 0; ; candidate += 1) {
    const code = String(candidate).padStart(6, "0");
    if (!near.has(code)) {
      return code;
    }
  }
}

export function nextRecoveryCode(): string {
  const state = readOwnerState();
  const code = state.recoveryCodes[state.usedRecoveryCodes];
  if (code === undefined) {
    throw new Error("The e2e tests have used every recovery code of the owner.");
  }
  writeOwnerState({ ...state, usedRecoveryCodes: state.usedRecoveryCodes + 1 });
  return code;
}
