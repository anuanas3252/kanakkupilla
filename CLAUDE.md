# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository state

Kanakkupilla is a single-user personal finance web app. It covers a multi-currency double-entry ledger, planning, loans, remittances, documents, and AI-assisted questions and capture. **M0 (foundation) is built on branch `m0-foundation`:** the backend skeleton (kernel, platform, database roles, forced RLS, migrations 0001 to 0004), the `identity` module (sign-in with TOTP, sessions, step-up, credential changes, admin CLI), the web app shell and sign-in page, the Compose stack (`postgres`, `migrate`, `api`, `caddy`), and the CI gates. **M1 onward is not started.** The design lives in `documents/`:

| Document | Read it when |
|---|---|
| [PRD.md](documents/PRD.md) | You need requirements and acceptance. Requirement IDs look like `LED-03` and `AT-07`. It is about 1,650 lines, so read only the sections you need. |
| [ARCHITECTURE.md](documents/ARCHITECTURE.md) | Before writing any code. It covers structure, data model, flows, and the decision log (`AD-xx`). It is approved. |
| [SECURITY.md](documents/SECURITY.md) | When touching auth, data access, files, outbound calls, AI, or the browser. It holds the security rules (`SR-xx`). |
| [TEST.md](documents/TEST.md) | When writing tests. It covers which tests a change needs, conventions, and the AT-to-test map. |
| [REVIEW.md](documents/REVIEW.md) | When reviewing code or self-reviewing before a commit. |
| [DESIGN.md](documents/DESIGN.md) | Before building or changing UI. It holds the dark-only tokens, components, chart rules, and the design rules (`DS-xx`). |
| [DELIVERY.md](documents/DELIVERY.md) | You need the R1 milestones (M0–M6), their plans and tasks, entry and exit gates, or which milestone delivers a requirement or `AT-xx`. |
| [plans/](documents/plans/) | You are executing a milestone. Each file is the test-first plan for one milestone, written when that milestone starts. |
| [Design preview](documents/design-artifact/Kanakkupilla/index.html) | You need to see a component or screen. Open it in a browser. DESIGN.md wins over it, and its CSS and `.kp-*` classes are preview-only, never app code. |

When documents disagree, the PRD wins until both are updated together. Record a new architecture decision as an ADR in `documents/adr/` and as a row in the ARCHITECTURE decision log.

## Commands

Run everything from the repository root with `make`. Run `make help` for the list. Python commands run in `backend/` through `uv run --locked`. Web commands run `pnpm --filter web ...`, and need `pnpm install --frozen-lockfile` first. Do not invent other commands. A new target goes in the `Makefile` with a `##` help line.

| Target | Runs |
|---|---|
| `make check-gitignore` | The ignore rules cover secrets and build output only |
| `make lint` | ruff (backend and `infra/scripts`), ESLint, and the raw-colour check |
| `make lint-infra` | The Compose policy check (SR-30) on the production, development and end-to-end configs, each with its exact host ports (443 and 80 for production and development, 9443 and 9080 for end-to-end) |
| `make typecheck` | mypy strict (backend, its tests, `infra/scripts`) and `tsc` |
| `make boundaries` | import-linter contracts and `tests/architecture` |
| `make test-unit` | Backend unit and tooling tests (parallel), then web unit tests |
| `make test-property` | Hypothesis tests in `tests/property` (exit 5, no tests, is accepted) |
| `make test-contract` | The OpenAPI snapshot test, then `make gen-client` must change nothing in `packages/api-client` |
| `make gen-client` | Exports the OpenAPI document and regenerates the web client in `packages/api-client` |
| `make test-int` | Fresh `kanakku-test` stack on `127.0.0.1:55432`, integration tests with `TEST_INT_WORKERS` (default 2), then the stack is always removed |
| `make test-e2e` | Playwright and axe against the `kanakku-e2e` stack on `127.0.0.1:9443` and `9080`. The stack is always removed. Run it alone: it uses fixed host ports, so do not start two runs at once |
| `make test-stack-up`, `make test-stack-down` | The `kanakku-test` stack alone. Do not use them while another run uses the stack |
| `make test-at ID=AT-07` | One acceptance scenario: `pytest --at AT-07` and `playwright test --grep @AT-07`. Either side may find no tests |
| `make test-ai`, `make test-recovery`, `make test-perf` | `tests/ai_eval`, `tests/recovery`, `tests/perf` (exit 5 is accepted until they have tests) |
| `make setup-secrets ENV=<dev\|test\|prod>` | Creates the missing secret files in `infra/secrets/<env>` and never overwrites |
| `make build` | Builds `kanakku/api` and `kanakku/caddy-web`, then checks them. The stacks never pull these images (AD-37) |
| `make up`, `make dev`, `make down` | Start the production stack (`kanakku-prod`), start the development stack (`kanakku-dev`), and stop both without removing a volume. `up` and `dev` first check the secret file access and the Compose policy of the real env file |
| `make migrate` | Runs the migrations of the production stack once, as `kanakku_migrator` |
| `make create-owner LOGIN=<name>`, `make maintenance-on`, `make maintenance-off` | The admin CLI, run in the `migrate` service of the production stack. `create-owner` shows the TOTP secret and recovery codes once |
| `make revoke-sessions` | The admin CLI command `revoke-sessions`, run in the `migrate` service of the production stack. It revokes every session of the owner (SECURITY §8, incident step 1) |
| `make scan` | Builds the images, then runs the dependency, static, secret, image, and licence scans (needs `gitleaks` and `trivy`) |
| `make check-design-bundle` | Builds the web app for production and fails if `data-design-guide` is in the bundle (DS-20) |
| `make check-style-injection` | Builds the web app for production and fails if the bundle can add a `<style>` element at runtime, which the CSP blocks (SR-24, ADR 0001) |
| `make ci` | Every gate in ARCHITECTURE §15 order: `check-gitignore`, `lint`, `lint-infra`, `typecheck`, `boundaries`, `test-unit`, `test-property`, `test-contract`, `test-int`, `scan`, `build`, `check-design-bundle`, `check-style-injection`, `test-e2e`, then `infra/scripts/at_report.py`. It stops at the first failure |

Tag every acceptance test with its ID: `@pytest.mark.at("AT-07")` in Python and `@AT-07` in the Playwright title. `backend/tests/acceptance_map.toml` lists which milestone owns each scenario. `make ci` fails when a scenario of a completed milestone has no tagged test.

## Editing the PRD

- Style is Simplified Technical English: short sentences, active voice, consistent terms. "Must" means required, "Should" means important, "May" means optional.
- Requirements are table rows with a stable ID, a release (R1 or Later), and a testable acceptance check. Cite and reuse IDs. Do not renumber them.
- Do not invent providers, countries, limits, or launch dates. Unknowns go in §17 (Open Decisions).
- A content change adds a row to the version history in the Document Control table and bumps the version and date in the header table.

## Rules every change must follow

These are the costly ones to break. The details are in the linked documents.

- **One write path for money.**
  - Only the API posts, and only through the `ledger.post*` database functions (AD-10).
  - AI, workers, and the dispatcher never post.
  - Nothing posts automatically. The user records due items (AD-27).
  - A correction is a reversal plus a new posting (AD-31).
  - Category, payee, note, and tags are editable labels with history. Amounts, accounts, dates, and currencies are not (AD-33).
- **Money is never binary floating point.**
  - Use `Decimal` and `numeric` for storage and arithmetic. JSON carries decimal strings.
  - No JavaScript `Number` arithmetic on money.
  - Round only at the posting boundary, through `kernel/money`.
- **Owner scope comes only from a `Principal`** (SR-01). Every owned table has `owner_id` and forced RLS, added in the migration that creates it (SR-02).
- **Modules talk only through `<module>.public`.**
  - `domain/` has no I/O.
  - Shared rules live once, in `kernel/` or `platform/` (ARCHITECTURE §6).
  - LangChain, LangGraph, and Langfuse live only in `assistant`.
- **One transaction per command.** It writes the posting, the idempotency result, the audit event, any job, and the outbox event together. Jobs are idempotent, and their payloads carry IDs only.
- **Outbound calls go only through `platform/http`.** Model calls go only through the `assistant` gateway. A new external provider needs a registry entry and owner approval.
- **Never log** money values, payees, document text, prompts, transcripts, or tokens.
- **Errors use RFC 9457 problem details** through `platform/web`. Another owner's record returns `404`.
- **Frontend.**
  - TanStack Query holds server data.
  - No optimistic financial updates.
  - Nothing sensitive in browser storage or URLs.
  - Render untrusted text as text.
- **Tests.** Integration tests use real PostgreSQL, Redis, and Celery, connected as the runtime roles. CI never calls a live model. Money, security, and isolation tests are never skipped.
