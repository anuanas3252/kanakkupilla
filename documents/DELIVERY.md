# Kanakkupilla R1 Delivery Plan

| **Item**   | **Value**                                                                                                  |
|------------|------------------------------------------------------------------------------------------------------------|
| Status     | Draft for owner review                                                                                     |
| Version    | 0.1                                                                                                        |
| Date       | 10 December 2026                                                                                           |
| Based on   | [PRD.md](PRD.md) 0.7, [ARCHITECTURE.md](ARCHITECTURE.md) 1.0, [SECURITY.md](SECURITY.md) 1.0, [TEST.md](TEST.md) 1.0, [REVIEW.md](REVIEW.md) 1.0, [DESIGN.md](DESIGN.md) 1.1 |
| Owner      | The user                                                                                                   |

This document turns the approved design into delivery work. It gives:

- the release scope (Section 1)
- how milestones, plans, and tasks fit together (Section 2)
- the milestones and the decisions that gate them (Sections 3 and 4)
- one section per milestone, with its plans, tasks, and exit gate (Sections 5 to 11)
- the release gate (Section 12)
- traceability from every R1 requirement and acceptance scenario to a milestone (Appendices A and B)
- the delivery calls made in this document, for the owner to check (Appendix C)

It does not restate rules. It cites PRD IDs (`LED-03`), architecture decisions (`AD-10`), security rules (`SR-01`), design rules (`DS-09`), and test sections (`TEST §3`). When this document and the PRD disagree, the PRD wins.

## 1. Release Scope

- **One release: R1, the React web app.** Every PRD row marked R1 is in scope.
- **Out of scope.** The 12 rows marked Later stay out: DLV-08, IMP-08, SAV-05, LON-07, NOT-08, MOB-01 to MOB-05, SCL-04, and IT-10. The PRD Section 5 features marked Later also stay out.
- **No dates.** Milestone readiness replaces dates (PRD 2.4, DLV-09). No date or estimate bypasses a gate.
- **R1 is done** when every check in PRD Section 18 passes, or the owner excepts it with an owner, reason, risk, and expiry date.

## 2. How the Work Is Organised

| **Level**  | **ID form** | **What it is**                                                                                           | **Done when**                                                                 |
|------------|-------------|----------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------|
| Milestone  | `M1`        | A PRD delivery step (DLV-01 to DLV-07). Milestones run in order.                                          | Its exit gate passes and the owner signs it off.                              |
| Plan       | `P1.3`      | One area of a milestone. It becomes one executable implementation plan file in `documents/plans/`.         | Its tasks are done and the software it adds works and is tested on its own.  |
| Task       | `T1.3.2`    | One reviewable change with its own tests. One task is one commit or a short series of commits.             | The Definition of Done below holds.                                            |

**Definition of Done for a task.**

1. The tests that TEST §3 requires exist and pass, including failure paths.
2. Acceptance tests carry their AT tag (TEST §4.3).
3. `make ci` passes locally (from M0 onward).
4. The REVIEW §7 self-review is done. No Blocker or Major finding is open.
5. Documents are updated where REVIEW §4.11 requires it.

**Executable plans.** This document lists every task in one line. Before a milestone starts, write its executable plan with step-by-step TDD tasks, exact files, and interfaces. The M0 plan exists: [plans/M0-foundation.md](plans/M0-foundation.md). Write later plans against the code that exists at that time, not now.

**Order and parallel work.**

- Milestones are sequential. A milestone starts only after the previous exit gate passes.
- Inside a milestone, plans run in the listed order unless a plan says it can run in parallel.
- **Phase 2 move** (laptop to home server, ARCHITECTURE 14.5) can happen any time after M1. It is a restore drill, not a milestone.
- **Real data** enters production only after the M1 exit gate (AD-30).

## 3. Milestones

| **ID** | **Name**         | **PRD step** | **Delivers**                                                                                           | **Acceptance scenarios** |
|--------|------------------|--------------|--------------------------------------------------------------------------------------------------------|--------------------------|
| M0     | Foundation       | DLV-01       | Repository, toolchain, CI gates, core Compose over HTTPS, roles, RLS, migrations, audit, owner sign-in with MFA, web shell. | None. Security and deployment checks only. |
| M1     | Financial core   | DLV-02       | Currencies and manual FX, ledger, accounts, transactions, transfers, reversals, corrections, labels, reconciliation, basic reports and dashboard, off-site database backup. | 11 |
| M2     | Daily planning   | DLV-03       | Durable jobs, dispatcher, Beat and schedules, subscriptions, bills and income, budgets, goals, loans, remittances, Today, review inbox, in-app notices. | 10 |
| M3     | Files and jobs   | DLV-04       | SeaweedFS lifecycle, ClamAV, CSV and XLSX import, document pipeline without OCR, Frankfurter rates, Web Push, full export, coordinated backup with objects. | 9 |
| M4     | AI               | DLV-05       | Model evaluation, inference servers, gateway and registry, OCR, embeddings, hybrid retrieval, `ask`, text `capture`, `setup`, drafts confirmation, Langfuse. | 17 |
| M5     | Voice            | DLV-06       | Voice proof of concept, then live voice through the same capture graph.                                 | 4 |
| M6     | Hardening        | DLV-07       | Performance, security review, accessibility audit, restore drill, runbooks, release acceptance.         | 1 |

## 4. Decisions That Gate Milestones

These come from PRD Section 17 and ARCHITECTURE 17.1. The owner decides each one before the milestone that needs it starts. The plans do not guess answers.

| **Decision**                                   | **Needed by** | **Default if the owner agrees**                     | **Effect if late**                              |
|------------------------------------------------|---------------|-----------------------------------------------------|-------------------------------------------------|
| Session timeouts                               | M0            | 30 minutes idle, 12 hours absolute. Configurable.    | None. Defaults ship and the owner can change them. |
| Python version                                 | M0            | 3.14 (builder call, ARCHITECTURE 17.1)              | Not applicable                                  |
| Off-site S3 service, region, and cost limit (GEO-07, DLV-09) | M1, plan P1.7 | None. The owner must choose.               | M1 cannot pass. Real data cannot enter (AD-30). |
| ClamAV on the laptop (about 1.5 GB RAM)         | M3            | Always on (OBJ-05)                                   | Uploads stay quarantined                        |
| Off-host alert for failed backups               | M3            | None. The owner must choose.                         | Backup failures alert only in-app               |
| Local LLM server and model (EVL-01)             | M4, after P4.1 | Chosen by evaluation                                | `ask`, `capture`, and `setup` cannot use private data |
| Embedding model and dimensions (EVL-02)         | M4, after P4.1 | Chosen by evaluation                                | Retrieval cannot start                          |
| PaddleOCR-VL release pin (REC-07)               | M4, after P4.1 | Chosen by evaluation                                | OCR stays off. Manual entry works.              |
| Phase 2 hardware (GPU or not)                   | M4            | None                                                 | AI runs slowly on the laptop, one feature at a time |
| Realtime voice stack (EVL-04)                   | M5, after P5.1 | Chosen by proof of concept                          | Live voice cannot ship                          |
| Performance targets approval (PER-01 to PER-09) | M6            | PRD values                                           | Release gate cannot pass                        |

## 5. M0 Foundation (DLV-01)

**Goal.** A clean host runs the core stack over HTTPS. The owner signs in with a password and TOTP. CI enforces every gate that later work relies on.

**Entry.** The owner confirms or defers the session timeouts.

**Requirements.** ACC-01 to ACC-03; SEC-01 (RLS scaffold), SEC-02, SEC-04, SEC-05, SEC-06 (session paths), SEC-07 (sign-in), SEC-09, SEC-10 (logs), SEC-11 (scans), SEC-12, SEC-13; AUD-01 (sign-in and access changes), AUD-02; PRV-04 to PRV-07; CMP-01 to CMP-07 and CMP-09 for the core services; CON-01, CON-08; MNT-01, MNT-03 to MNT-05; SCL-01; FRE-01 to FRE-03, FRE-05, FRE-06, FRE-11 (session part); UX-01 to UX-03 for the shell and sign-in.

**Executable plan:** [plans/M0-foundation.md](plans/M0-foundation.md).

### P0.1 Repository and toolchain

- **T0.1.1** Repository layout (ARCHITECTURE 5), `.gitignore` fix, root `Makefile`, pnpm workspace, README stub.
- **T0.1.2** Backend package with uv, ruff, mypy strict, pytest, and import-linter contracts for ARCHITECTURE 6.3 rules 1 to 4 and SR-18.
- **T0.1.3** Web app scaffold: Vite, React, TypeScript strict, TanStack Router and Query, Zustand, React Hook Form, Zod, Tailwind CSS v4, ESLint rules for DS-19, SR-22, and SR-23, and Vitest.

### P0.2 Kernel and platform core

- **T0.2.1** `kernel/errors`, `kernel/ids` (UUIDv7, AD-21), and `kernel/clock`.
- **T0.2.2** `kernel/redaction` and `platform/telemetry`: JSON logs with a field allowlist and correlation IDs (SR-20, UT-05 log part).
- **T0.2.3** `platform/config`: settings, with secrets read only from `/run/secrets` (SR-10).
- **T0.2.4** `platform/web`: app factory, RFC 9457 problem details (AD-18, CON-01), and liveness.
- **T0.2.5** Key derivation and AES-GCM sealing for restricted fields (ARCHITECTURE 11.5, SR-11).

### P0.3 Database foundation

- **T0.3.1** PostgreSQL init: extensions, every runtime role with its own password and statement timeout, the `setup-secrets` script, and the test stack.
- **T0.3.2** Alembic baseline migration: all 13 schemas, `ops.maintenance`, and base grants. Integration harness: a template database, one database per test worker, and one engine per runtime role (IT-07).
- **T0.3.3** RLS migration helper and guard tests: forced RLS on every owned table (SR-02), role attributes (SR-09), `SECURITY DEFINER` lint (SR-08), and the privilege matrix scaffold (IT-20).
- **T0.3.4** `Principal` and the unit of work with owner context and statement timeouts. Fail-closed test (SR-01, AD-02).
- **T0.3.5** Audit writer and the append-only test (AUD-01, AUD-02, SR-06).
- **T0.3.6** Readiness checks and maintenance mode (CMP-07).

### P0.4 Identity

- **T0.4.1** Identity domain rules: password hashing (SEC-04), TOTP with a replay guard, recovery codes, login normalisation, and the throttle delay.
- **T0.4.2** Identity schema: tables, RLS, `SECURITY DEFINER` functions for sign-in and session resolution, and grants.
- **T0.4.3** Admin CLI: `create-owner` (AD-23), `revoke-sessions`, and `maintenance on|off`.
- **T0.4.4** Security gate: session validation to `Principal`, CSRF, Origin, maintenance, and the public-route allowlist (SR-03, SR-05, SEC-05, SEC-06).
- **T0.4.5** Sign-in with TOTP or a recovery code, throttling (AD-17, SEC-07), and audit (ACC-01, ACC-02).
- **T0.4.6** Session routes: current session, sign-out, session list, revoke all (ACC-03), and step-up (SR-32).
- **T0.4.7** Credential changes: password, recovery codes, and TOTP re-enrolment. Each one revokes the other sessions (SEC-05).
- **T0.4.8** Route inventory and error-shape tests (SR-03, SR-05, SR-31).

### P0.5 Contract and web foundation

- **T0.5.1** OpenAPI export, generated client in `packages/api-client` (AD-19, FRE-05), snapshot, drift check, and Schemathesis (CON-08).
- **T0.5.2** `theme.css` from DESIGN 15, the token contrast test, and the raw-colour and dark-variant searches (DS-01, DS-02, DS-05).
- **T0.5.3** Shared UI for M0 (button, input, form field, status badge, empty and error states, toaster, app shell) and the `/_design` route (DS-20).
- **T0.5.4** API client wrapper (CSRF header, problem mapping), in-memory session store, and sign-out across tabs (FRE-06, FRE-11).
- **T0.5.5** Sign-in page (ACC-01, ACC-02, UX-03, UX-05).
- **T0.5.6** Authenticated shell and the security settings page (ACC-03, SEC-05).

### P0.6 Deployment and CI

- **T0.6.1** Images (`python-base`, `caddy-web`) and the Caddyfile: `tls internal`, ARCHITECTURE 11.7 headers, body limit, request ID, and routing (SEC-02, SR-24).
- **T0.6.2** `compose.yaml` core subset (`caddy`, `migrate`, `api`, `postgres`), networks, secrets, hardening, `compose.dev.yaml`, and the compose policy check (CMP-01 to CMP-04, SR-30).
- **T0.6.3** Security scans and the exceptions file with an expiry check (SEC-11, MNT-05, SR-29, SECURITY 9).
- **T0.6.4** End-to-end tests: sign-in, revoke, sign-out across tabs, headers, and axe (UX-02, UX-03).
- **T0.6.5** `make ci`, the CI workflow, the AT coverage report (TEST §4.3), the README setup, and the Phase 1 deploy runbook (MNT-04, CMP-09).

### M0 exit gate

- A clean host runs `make setup-secrets`, `make up`, and `make create-owner`. The owner signs in at `https://kanakku.localhost` with a password and TOTP (DLV-01).
- `make ci` passes in CI.
- Tests pass for: ACC-01 to ACC-03, SEC-04, SEC-05, the route inventory, CSRF and Origin, forced RLS, role attributes, role privileges, append-only audit, log redaction, compose policy, and response headers.
- IT-15 passes for the core subset. IT-20 passes for its session, revocation, CSRF, Origin, and service-role parts.

**Status (2026-12-11).** M0 is built on branch `m0-foundation` and checked on a clean clone of commit `7115512`. This check passed:

- `make setup-secrets ENV=prod`, `make build`, and `make up` start `postgres`, `api`, and `caddy` healthy, and `migrate` exits 0. `docker ps` shows only `127.0.0.1:80` and `127.0.0.1:443`, both on `caddy`.
- The owner was created through the admin CLI with the password on stdin. A scripted sign-in through Caddy with a password and a computed TOTP code returned 200. The cookie is `__Host-kp_session` with `Secure`, `HttpOnly`, `SameSite=Lax`, and `Path=/`. The security headers are present. One session shows as the current one. Sign-out without the CSRF token returns 403, and with it returns 204. The session then returns 401.
- `make ci` passes in order: static checks, 38 architecture tests, 1,505 backend tests, 599 web tests, 8 contract tests, 594 integration tests, the dependency, static, secret, image, and licence scans, the image build, the design-bundle and style-injection checks, and 21 end-to-end tests. The acceptance report lists 52 scenarios, none due (M0 owns none).

**Not run, because it needs the owner:**

- The CI run on a pushed branch. No push was made. The first run on a native Docker Engine is the first test of ADR 0003 on Linux without Docker Desktop, and of the `/_design` screenshot baselines, which were made on Ubuntu 26.04 while CI uses 24.04. Push the branch, open a pull request into `dev`, and merge only on four green jobs.
- A browser sign-in with the owner's own authenticator, and the interactive `make create-owner` password prompt. The scripted check used the same API and the same CLI with `--password-stdin`.
- A look at forced-colours contrast on `/_design`. The axe contrast rule is off in that one run (T32).

The open owner decisions are in Appendix C, items 13 and 14. The CVE-2026-78661 exception expires on 2027-01-09.

## 6. M1 Financial Core (DLV-02)

**Goal.** Post, reverse, correct, transfer, and reconcile multi-currency entries, with the balance enforced in PostgreSQL. Show basic reports and a dashboard. Take an off-site database backup that restores. After this gate, real data may enter (AD-30).

**Entry.** M0 gate passed. The owner chose the off-site S3 service, region, and a usage and cost limit (Section 4).

**Requirements.** SET-01, SET-02; LED-01 to LED-09; CUR-01, CUR-02; FX-01 to FX-03, FX-05 to FX-07; TXN-01 to TXN-06, TXN-08; BR-01 to BR-12; JRN-01 to JRN-12 (JRN-10 manual check); GEO-01 to GEO-06, GEO-09 (manual override and reversal reuse); ANA-01, ANA-02; DSH-01, DSH-02, DSH-05, DSH-06; RPT-02 (filtered transactions), RPT-03; AUD-01 (posting, reversal, export); CON-02 to CON-05, CON-07; REL-01; SCL-03; MNT-02; FRE-04, FRE-07; UX-04 to UX-06 for these screens; DAT-02, RCV-03, RCV-09, and RCV-11 for the database; DLV-09 for the S3 service.

### P1.1 Money kernel

- **T1.1.1** `kernel/money`: `Money`, ISO 4217 minor units, `ROUND_HALF_EVEN` at the posting boundary only, and the strict types `DecimalString`, `CurrencyCode`, and `CountryCode`. JSON numbers are rejected. Unit and property tests with JPY, USD, KWD, and CLF (BR-01, BR-04, BR-08, FX-06, FX-07, CON-02).
- **T1.1.2** `kernel/fx`: conversion with evidence, the rate convention (BR-03), carried-forward rates for up to 7 days (AD-25), and the incomplete state (BR-05). Golden FX cases (TEST 5.3).

### P1.2 Currency and settings

- **T1.2.1** `currency` schema: ISO 4217 and ISO 3166 reference tables, enabled currencies, and `fx_evidence` with author and reason for manual rates (FX-01, FX-03, BR-06, GEO-01, GEO-02).
- **T1.2.2** Manual rate entry and override. Settings for display currency with no default (GEO-03) and time zone (SET-01). Changing the display currency rewrites nothing (SET-02, GEO-04).

### P1.3 Ledger core

- **T1.3.1** `ledger` schema: accounts, nominal accounts, categories with the system categories *Fees*, *Interest*, and *FX cost*, postings, journal lines, posting details, line categories, and label history. Decimal-places trigger. RLS (ARCHITECTURE 7.4).
- **T1.3.2** `ledger.post` and `ledger.post_many` as `SECURITY DEFINER` functions, and the deferred balance trigger (AD-10, JRN-04, JRN-05). AT-22 runs as the runtime role.
- **T1.3.3** `platform/idempotency` (RFC 8785 hash, owner and operation scope, JRN-11, CON-03) and `platform/outbox` (event table and writer, JOB-01, JOB-02). AT-14, AT-30.
- **T1.3.4** Posting builder in `ledger/domain`: sign rules per account nature (LED-01), splits that sum exactly (TXN-04), the cross-currency ledger currency rule, and *FX cost* and rounding lines (AD-26, BR-12, JRN-09). Property tests (UT-07).
- **T1.3.5** Accounts: create with an opening posting (JRN-06), list, archive (LED-07), and balance on read (AD-11, LED-06).
- **T1.3.6** `record_transaction`: income, expense, transfer with fee (LED-05), card charge and payment, split, and linked refund (TXN-08). One unit of work with idempotency, audit, and outbox (JRN-12). AT-01 to AT-04.
- **T1.3.7** Reverse and correct (AD-31, LED-04, JRN-07, JRN-08, BR-11): reuse FX evidence, one reversal per posting, the reconciled-period conflict, and link moves. AT-21, AT-34.
- **T1.3.8** Labels (AD-33): relabel with `If-Match` (CON-05), label history, and fixed system categories. Reports group by the current label.
- **T1.3.9** Reconciliation: statement balance and date, matched items, the difference, and an audited reopen (LED-08).
- **T1.3.10** `cli.py verify-ledger` (JRN-10 manual check).

### P1.4 Transaction queries and export

- **T1.4.1** Transaction list: keyset pagination (TXN-06, CON-04), filters, full-text search on payee, note, and description (TXN-05), and `EXPLAIN` tests (SCL-03).
- **T1.4.2** Filtered transaction CSV export, streamed, with formula escaping (RPT-02, SR-17), step-up (SR-32), and audit.

### P1.5 Reporting

- **T1.5.1** Reporting queries: balances and net worth at the as-of rate, income, expense, and cash flow at the transaction-date rate (AD-24), groupings (ANA-01, ANA-02), and the stated basis with carried-forward and missing rates (DSH-06, FX-05). Totals reconcile to journal lines. AT-09.
- **T1.5.2** Dashboard endpoint in one `REPEATABLE READ` snapshot (DSH-01, DSH-02, DSH-05, ARCHITECTURE 10.3) and the monthly cash-flow report (RPT-03).

### P1.6 Web financial core

- **T1.6.1** `shared/money` formatter, `MoneyAmount`, `FreshnessChip`, and the amount input that parses with a decimal library (DS-09, DS-10, DS-21). Money format tests.
- **T1.6.2** Settings pages: display currency, time zone, enabled currencies, and manual rates.
- **T1.6.3** Account pages: list, create with an opening balance, detail with the balance, archive, and reconcile.
- **T1.6.4** Transaction pages: list with filters in URL state (FRE-04), a virtualised table, create forms (income, expense, transfer, split, refund), the idempotency-key mutation helper, no optimistic updates (FRE-07), inline relabel with history, and the reverse and correct flows with the reconciled-period choice.
- **T1.6.5** Basic dashboard: net worth hero, assets and liabilities, income, expense, and cash flow chart with a table view and text summary (DS-11, UX-04), and `FilterBar`.

### P1.7 Database backup (AD-30)

- **T1.7.1** `backup-runner` image (`pg_dump`, restic) and `backup run`: maintenance window, `pg_dump -Fc`, manifest, `restic backup`, `restic forget --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune`, `restic check`, and a recorded result. `make backup-now`.
- **T1.7.2** `make restore` on a clean host, with verification of ledger invariants and idempotency records (RCV-05, database part). Recovery test in `backend/tests/recovery`.
- **T1.7.3** A nightly host timer runs `make backup-now` until M2 schedules replace it. The runbook documents it (Appendix C).

### M1 exit gate

- AT-01, AT-02, AT-03, AT-04, AT-09, AT-14, AT-21, AT-22, AT-30, AT-34, and AT-37 pass. AT-37 runs with no automatic provider configured.
- UT-01 (ledger, FX, permissions), UT-07, IT-01, IT-18 (Query, Zustand, and URL parts), IT-19, and the IT-20 ledger grants pass.
- A database backup to the chosen off-site S3 service restores on a clean host and verifies (AD-30, DLV-02).
- The owner signs off. Real data may enter from here.

## 7. M2 Daily Planning (DLV-03)

**Goal.** Durable jobs and schedules run. Due items, budgets, goals, loans, remittances, Today, and notices use the same ledger rules. Nothing posts automatically (AD-27).

**Entry.** M1 gate passed.

**Requirements.** JOB-01 to JOB-12; REL-03, REL-07; SCL-02; SUB-01 to SUB-06; BIL-01 to BIL-06; BUD-01 to BUD-03; SAV-01 to SAV-04, SAV-06; LON-01 to LON-06, LON-08 to LON-10; REM-01 to REM-05, REM-07; DSH-03, DSH-04; RPT-01; JRN-10 (nightly); DAY-01 to DAY-06; NOT-01 to NOT-06, NOT-11 (in-app); FRE-08 and FRE-10 (events stream), FRE-11 (streams); RET-01, RET-06; DAT-04 (logs); DLV-03.

### P2.1 Durable jobs

- **T2.1.1** Redis, the Celery app, and queue settings (ARCHITECTURE 7.5 Celery settings). Compose services: `redis`, `dispatcher`, `beat`, `worker-notifications`, `worker-maintenance`.
- **T2.1.2** `ops.jobs` and `platform/jobs`: enqueue inside the unit of work, then claim, lease, save the result, and classify errors (JOB-05, JOB-06). `Principal.for_job`.
- **T2.1.3** Dispatcher: `LISTEN ops_new` with a 5-second poll, outbox fan-out from a static map, publish with `task_id = job_id`, and re-publish of stale jobs (JOB-03, JOB-04, AD-15). AT-25, IT-02, IT-12.
- **T2.1.4** `kernel/recurrence`: month-end clamp, `zoneinfo`, and DST rules, with property tests (SUB-03). AT-08.
- **T2.1.5** `ops.schedules` and `ops.occurrences`, and `scan_schedules` from Beat every 60 seconds. Catch-up creates one job per occurrence (JOB-09 to JOB-11). A "while you were away" digest. AT-26, IT-17.
- **T2.1.6** Nightly maintenance: balance snapshots (RPT-01), a balance rebuild sample (JRN-10), the ledger invariant check, and the stalled-job check. The nightly backup schedule replaces the M1 host timer.
- **T2.1.7** Job observability: job states for Today (JOB-12) and the Prometheus `/metrics` endpoint on the internal network (ARCHITECTURE 12.5).

### P2.2 Planning

- **T2.2.1** Due items in `planning`: subscriptions with price history (SUB-01, SUB-02, SUB-06), and recurring income and bills (BIL-01). **Record** opens a prefilled posting with `source = due_item`. **Match** links an existing posting (BIL-03, SUB-04, AD-27).
- **T2.2.2** Budgets: category and period, currency and FX basis, thresholds, and alerts (BUD-01 to BUD-03).
- **T2.2.3** Savings goals: linked transfers, withdrawals, progress and remaining amount, and templates (SAV-01 to SAV-04, SAV-06).
- **T2.2.4** Cash calendar and planned cash left, with freshness and a source explanation for every figure (BIL-02, BIL-04 to BIL-06, SUB-05). AT-20.

### P2.3 Debt

- **T2.3.1** Loan domain: amortized, interest-only, and custom schedules, day counts, rounding, rate and term changes, and the extra-payment choice (LON-02, LON-03, LON-05, LON-06, LON-08, LON-09). Golden cases (UT-09).
- **T2.3.2** Loans module: terms, schedules as plans, recorded payments with principal, interest, and fees, and statement reconciliation (LON-01, LON-04, LON-10). AT-06, AT-41 to AT-44.
- **T2.3.3** Remittances: parties, statuses, the sent leg through `clearing:remittance-in-transit`, the received leg, fees, *FX cost* (AD-26), and cancel or return by reversal (REM-01 to REM-05, REM-07). AT-05.

### P2.4 Today and review

- **T2.4.1** Today query: due and overdue items, uncategorized entries, missing and stale rates, failed and uncertain jobs, reconciliation warnings, and the last balance update (DAY-01 to DAY-03).
- **T2.4.2** Review inbox: single and bulk relabel with a result per row (DAY-04). Category rules in `suggest` or `auto` mode, with audit (DAY-05, DAY-06).

### P2.5 In-app notifications

- **T2.5.1** `notify` schema: notices with an event class and an opaque reference, and preferences for channels, schedules, digests, quiet hours, and priority. Security notices ignore routine preferences. The M0 sign-in and credential audit events become security notices (NOT-01 to NOT-06).
- **T2.5.2** `GET /api/v1/events` (SSE): 15-second heartbeat, a session check on each heartbeat, and invalidate-only events (FRE-10). Sign-out closes the stream (ARCHITECTURE 8.9).

### P2.6 Web planning

- **T2.6.1** Today screen (DESIGN 8.4), `AttentionItem`, `DueItemRow`, and the record and match flows.
- **T2.6.2** Subscriptions, bills and income, cash calendar, and planned cash left.
- **T2.6.3** Budgets and goals (`ProgressMeter`), loans with the schedule table, and remittances with detail.
- **T2.6.4** Dashboard additions (DSH-03, DSH-04, net worth history), the notification centre and settings, and the SSE client.

### P2.7 Retention, first part

- **T2.7.1** Retention job for security logs at 90 days (RET-06). Audit and posted records stay until the owner deletes them (RET-01). A documented retention rules page (DAT-04).

### M2 exit gate

- AT-05, AT-06, AT-08, AT-20, AT-25, AT-26, and AT-41 to AT-44 pass.
- UT-03, UT-09, IT-02, IT-12, IT-17, and IT-18 (SSE part) pass.
- Exactly one Beat process runs (JOB-09). Budgets, subscriptions, savings, loans, remittances, and Today use the same ledger rules (DLV-03).

## 8. M3 Files and Jobs (DLV-04)

**Goal.** Files enter safely. Imports stage and commit atomically. Automatic FX rates arrive. Web Push works. The coordinated backup includes objects.

**Entry.** M2 gate passed. The owner decided the ClamAV approach and the off-host backup-failure alert.

**Requirements.** OBJ-01 to OBJ-07, OBJ-09 to OBJ-11; SEC-08; IMP-01 to IMP-07, IMP-09, IMP-10; TXN-07; REM-06; REC-01, REC-03 to REC-05; REC-06 (TXT, PDF text, SVG rasterising); FX-04; GEO-07, GEO-08, GEO-09, GEO-10; NOT-07, NOT-09, NOT-10, NOT-11 (push); DAT-01 to DAT-03; RET-02, RET-04, RET-07; RCV-01 to RCV-15; CON-10; REL-02; PRV-09; CMP-01 (complete core); DLV-04.

### P3.1 Object storage

- **T3.1.1** SeaweedFS service and `platform/storage` with timeouts and retries. One bucket prefix per test worker (IT-07).
- **T3.1.2** `documents` schema: documents and versions with storage, malware, and index states, and server-generated keys (OBJ-01 to OBJ-04).
- **T3.1.3** Streaming upload: size limits at three layers (OBJ-06), SHA-256, quarantine key, `202`, and the `documents.validate` job.
- **T3.1.4** ClamAV service and the validate job: signature against type, limits, free disk, scan, then activate or stay quarantined (AD-20, OBJ-05, SEC-08).
- **T3.1.5** Download: owner check, attachment, `nosniff`, and `CSP: sandbox`. SVG is never rendered inline. Previews are server-rasterized PNGs (SR-16, OBJ-11).
- **T3.1.6** Deletion order, the deletion manifest, and idempotent object deletion (OBJ-10, RCV-12). Nightly object reconciliation (OBJ-09). Failed temporary uploads are deleted after 7 days (RET-04). AT-35.
- **T3.1.7** Hostile corpus fixtures (TEST 5.4).

### P3.2 Imports

- **T3.2.1** `imports` schema: batches, mappings and templates, and staged rows with raw values, checksum, parsed values, and errors with row numbers (IMP-03).
- **T3.2.2** Parser sandbox subprocess: UTF-8 CSV, and XLSX through `openpyxl` (`read_only`, `data_only`, `keep_links=False`) with `defusedxml`. CPU, memory, and time limits (IMP-09, SR-15). AT-48.
- **T3.2.3** `imports.detect_columns` and `imports.parse` jobs with progress (IMP-07) and duplicate candidates (IMP-04).
- **T3.2.4** Row review (accept, skip, fix) and commit in one transaction through `post_many` with an idempotency key (IMP-05, AD-14). Batch reversal (IMP-06). AT-07.

### P3.3 Document pipeline without OCR

- **T3.3.1** `documents.extract` routing: TXT decode, PDF text through pypdfium2, and SVG rasterising with resvg in a sandbox (REC-06). Image and scanned pages wait in `pending` until M4. Manual entry always works (REC-04).
- **T3.3.2** Attach documents to postings and remittances (TXN-07, REM-06, REC-01, REC-03). Corrections move the links (AD-31).

### P3.4 FX provider

- **T3.4.1** `platform/http`: timeouts, bounded retries, circuit breaker, and the host allowlist (REL-02, CON-10, ARCHITECTURE 12.2).
- **T3.4.2** Frankfurter MCP adapter through `get_rates`: ISO 4217 filter (GEO-10), provider metadata, blended or pinned per pair (AD-32), and validation. Daily fetch, backfill, and on-demand fetch. Stale marking (FX-04, FX-05, GEO-08, GEO-09). AT-50, IT-25.

### P3.5 Web Push

- **T3.5.1** VAPID keys, subscriptions per device, the push host allowlist, generic payloads, and revocation on `404`, `410`, or sign-out (NOT-07, NOT-09, NOT-10).
- **T3.5.2** Service worker for push only, permission UX, and safe deep links that post nothing (NOT-11). AT-51, IT-26.

### P3.6 Export and erase

- **T3.6.1** Full data export job in a documented machine-readable format, stored at `exports/{export_id}`, with step-up and audit (DAT-01). Audit search and export page (PRD 12.1).
- **T3.6.2** `cli.py erase-instance` with step-up and the backup disclosure (DAT-03, RET-07, RCV-15).

### P3.7 Coordinated backup and restore

- **T3.7.1** Backup with objects: inventory and checksums in the manifest, the `backup_in_progress` lock that holds deletions, object copy, restic, and a random-object check (RCV-01, RCV-02, RCV-09).
- **T3.7.2** Restore: objects after the database, the deletion manifest applied, and inventory, checksum, and source-link checks (RCV-04 to RCV-06, RCV-12). AT-15, AT-31, AT-45, AT-46, IT-16, IT-23.
- **T3.7.3** The off-host backup-failure alert the owner chose, and the optional local second copy (RCV-14).

### P3.8 Web

- **T3.8.1** Import wizard: upload, map, preview, fix, commit, progress, and batch reversal.
- **T3.8.2** Documents: upload, list, `JobStateChip`, download, and attach. Push settings. Export page.

### M3 exit gate

- AT-07, AT-15, AT-31, AT-35, AT-45, AT-46, AT-48, AT-50, and AT-51 pass.
- IT-11, IT-15 (all core services), IT-16, IT-23, IT-24 (CSV, XLSX, TXT, PDF text, SVG), IT-25, and IT-26 pass.
- SeaweedFS, imports, outbox, Celery, and reconciliation pass their failure tests (DLV-04).

## 9. M4 AI (DLV-05)

**Goal.** Local AI answers cited questions, captures drafts that post only after exact-version confirmation, and guides setup. OCR fills receipt drafts.

**Entry.** M3 gate passed. P4.1 runs first. Its results feed the owner's model decisions (Section 4) before P4.2 uses private data.

**Requirements.** AI-01 to AI-12; RAG-01 to RAG-09; LC-01 to LC-03; LF-01 to LF-05; HYR-01 to HYR-12; LGR-01 to LGR-08; OBJ-08; CAP-01, CAP-03 to CAP-08; ONB-01, ONB-02; AIV-01, AIV-05 to AIV-09; REC-02, REC-06 (OCR), REC-07, REC-08; EVL-01 to EVL-03, EVL-06 (generation, embedding, OCR), EVL-07, EVL-08, EVL-10 (OCR); PRV-01, PRV-02, PRV-08, PRV-10 to PRV-14; SEC-14; RET-03, RET-05; CON-06, CON-09; PER-05 to PER-07; JOB-08; UX-06 (help in AI); DLV-05.

### P4.1 Evaluation and selection

- **T4.1.1** `backend/tests/ai_eval` harness and versioned synthetic datasets for the PRD 11.8 cases, run with fake models in CI (UT-04, LF-04, TEST 5.5).
- **T4.1.2** Local evaluation runs for generation, embeddings, and OCR (EVL-01 to EVL-03, EVL-07, EVL-10). A decision record for the owner. `infra/scripts/fetch-models`.

### P4.2 Inference, gateway, and tracing

- **T4.2.1** Inference servers (`llm`, `embedder`, `ocr`) in the `ai` profile on the `inference` network. The `ai` service skeleton (`entrypoints/ai.py`).
- **T4.2.2** `ops.provider_registry` and `cli.py approve-provider` with step-up and audit. Gateway with the registry check, limits, budgets, and a semaphore. No automatic cloud fallback (PRV-01, PRV-02, PRV-13, PRV-14, SR-19, SR-25). AT-33, AT-38, AT-52.
- **T4.2.3** Langfuse in the `obs` profile: redaction mask, sampling, a bounded queue, and outage tolerance (LF-01 to LF-03, AI-11, AI-12). IT-05, UT-05.

### P4.3 OCR, chunking, embeddings, retrieval

- **T4.3.1** OCR route in `documents.extract`: pages and regions, model version, draft field values (REC-02, REC-07, REC-08), and language detection with correction (EVL-08). AT-23, AT-49.
- **T4.3.2** Index versions, chunks with `tsv` and an untyped `vector`, partial HNSW indexes created through a `SECURITY DEFINER` function, and the `searchable_chunks` view (AD-13, RAG-01, HYR-01, HYR-02, HYR-04, HYR-05).
- **T4.3.3** `documents.index` job: chunk, embed in batches, and mark ready. Reindex builds, validates, then activates (OBJ-08, HYR-06). AT-27, AT-39.
- **T4.3.4** `hybrid_search`: full-text search, HNSW, and RRF with `k = 60` (HYR-03, HYR-07). Deletion excludes sources first (AT-13, AT-24). Product help indexed at deploy (AD-28, UX-06). IT-03.

### P4.4 AI read tools

- **T4.4.1** `reporting_ai` views and `kanakku_ai` grants (SEC-14). Tools wrap reporting queries with fixed arguments and store results with their basis (HYR-08, HYR-09, SR-27). IT-04.

### P4.5 Graphs and drafts

- **T4.5.1** `ai` schema and LangGraph checkpoint tables, with RLS and a deletion cascade (LGR-02, LGR-07, LGR-08, AI-07, RET-03).
- **T4.5.2** Run API and SSE with `Last-Event-ID` resume (CON-09, FRE-08), cancellation (LGR-06), and graph versions.
- **T4.5.3** `ask` graph: classify, plan, tools, retrieve, compose with number slots, and verify (AD-12, AI-03 to AI-05, AI-08, RAG-09). AT-10, AT-11, AT-12.
- **T4.5.4** `capture` graph for text: extract, validate, ask for missing fields, duplicate check, preview, and await confirmation (CAP-01, CAP-03, CAP-04, CAP-07, LGR-01, LGR-03). AT-16, AT-18.
- **T4.5.5** `drafts` module in the API: confirm the exact version with an idempotency key through the same command as manual entry (CAP-05, CAP-06, CAP-08, AIV-06, AIV-07, AIV-09, CON-06, LGR-04, LGR-05). AT-19, AT-29, IT-08 (text), IT-13.
- **T4.5.6** `setup` graph: display currency with no default, time zone, first account draft, and first import or transaction. Skip, back, and edit (ONB-01, ONB-02). AT-36.
- **T4.5.7** Feedback linked to the Langfuse trace (AI-09, LF-05). Conversation deletion (AI-07). AI history and trace retention (RET-03, RET-05).

### P4.6 Web assistant

- **T4.6.1** Assistant pages: conversation, streaming with slot placeholders, `CitationChip` with a source panel, query scope and FX basis (AI-08), feedback, and history controls. Markdown with raw HTML off (SR-22, DS-17).
- **T4.6.2** Quick capture sheet, `DraftPreview`, and confirmation. Guided setup flow. Receipt OCR draft review.

### M4 exit gate

- AT-10 to AT-13, AT-16, AT-18, AT-19, AT-23, AT-24, AT-27, AT-29, AT-33, AT-36, AT-38, AT-39, AT-49, and AT-52 pass.
- UT-04, UT-06, UT-08, IT-03 to IT-06, IT-08 (text), IT-13, IT-21 (generation, embedding, OCR), IT-22 (OCR), and IT-24 (OCR routes) pass.
- PER-06 and PER-07 are measured and recorded. The generation, embedding, and OCR configurations are registered (EVL-06, DLV-05).

## 10. M5 Voice (DLV-06)

**Goal.** Interruptible live voice feeds the same capture graph. Nothing posts without on-screen confirmation.

**Entry.** M4 gate passed. P5.1 runs first. Its result feeds the owner's voice-stack decision before P5.2.

**Requirements.** CAP-02; VOI-01 to VOI-12; AIV-02 to AIV-04; FRE-09, FRE-11 (WebRTC), FRE-12; PRV-03; OBJ-12; CMP-10; UX-07; EVL-04, EVL-05, EVL-06 (voice), EVL-09, EVL-10 (voice); PER-08; DLV-06.

### P5.1 Proof of concept

- **T5.1.1** Proof-of-concept harness for at least two local stacks: transport, finalized events, interruption, reconnect, resource use, and manual fallback (EVL-04, EVL-05). English voice corpus (EVL-10). Decision record. Register the chosen stack (EVL-06).

### P5.2 Voice integration

- **T5.2.1** `assistant/voice` adapter: `create_session` with a short-lived credential, and the incoming and outgoing events (VOI-10, PRV-03). `voice` service in the `voice` profile. CSP update for the voice origin.
- **T5.2.2** `ai.voice_sessions` with one active session per owner and explicit handoff (VOI-08, FRE-12). No stored audio (VOI-09, AIV-03, OBJ-12).
- **T5.2.3** Finalized transcripts drive the capture graph. Partial transcripts never confirm (VOI-03, VOI-04). A correction creates a new version (VOI-05). Interruption cancels (VOI-06, VOI-07).

### P5.3 Web voice

- **T5.3.1** WebRTC session, DataChannel control, and WebSocket fallback (FRE-09, VOI-01, VOI-02). `VoiceStateIndicator`. Microphone permission UX (AIV-02, CMP-10). Speech-processing disclosure (AIV-04).
- **T5.3.2** Transcript editing (UX-07), the `DraftPreview` voice line, and text fallback on any failure (VOI-11, AIV-08).

### M5 exit gate

- AT-17, AT-28, AT-32, and AT-40 pass.
- IT-09, IT-14, IT-21 (voice), and IT-22 (voice) pass. PER-08 budgets are set and measured (DLV-06).

## 11. M6 Hardening (DLV-07)

**Goal.** Prove the release gates on production-like data and the reference hardware.

**Entry.** M5 gate passed.

**Requirements.** PER-01 to PER-04, PER-09; SEC-11 (final); UX-02 audit; RCV-07, RCV-08, RCV-10, RCV-13; REL-04 to REL-06; CMP-08, CMP-09; MNT-04; PRD 15.3 alerts; DLV-07, DLV-09.

### P6.1 Performance

- **T6.1.1** `backend/tests/perf/generate.py` builds the PRD 9.1 reference workload and the 10,000-row import file (TEST 5.1).
- **T6.1.2** Performance runs on the reference hardware, `EXPLAIN` review, and tuning. The report names the hardware and background load (PER-01 to PER-04, PER-09). AT-47.

### P6.2 Security review

- **T6.2.1** Walk every SR rule against the code. Run a dynamic scan against the local stack (SEC-11). Clean dependency and image scans. Exceptions recorded with expiry dates.

### P6.3 Accessibility audit

- **T6.3.1** axe on every route, keyboard walk-through, reduced motion, and forced colours. Fix every critical barrier (UX-02, UX-03, DS-14, DS-16).

### P6.4 Recovery

- **T6.4.1** Restore drill on a clean host with production-like data. Measure RPO and RTO (RCV-07, RCV-08, RCV-13, REL-04, REL-05). Re-run AT-15, AT-31, AT-45, and AT-46.

### P6.5 Operations

- **T6.5.1** Runbooks: deploy, rollback, provider outage, backup, restore, failed restore, missing key, object mismatch, off-site recovery, and security events (RCV-10, MNT-04).
- **T6.5.2** Alerts from PRD 15.3, each with an owner, severity, runbook, and safe payload. Resource-exhaustion tests (CMP-08). Availability wording (CMP-09, REL-06).

### P6.6 Release acceptance

- **T6.6.1** Walk the PRD Section 18 list. User acceptance of Today, guided setup, review inbox, recurring items, planned cash left, and receipt capture. Export and deletion on production-like data. Owner sign-off.

### M6 exit gate

PRD Section 18 passes in full, or the owner excepts each open item with an owner, reason, risk, and expiry date.

## 12. Release Gate

PRD Section 18 is the release gate. This table shows where each check is first proven. M6 runs all of them again.

| **PRD 18 check (short form)**                                                         | **First proven** |
|---------------------------------------------------------------------------------------|------------------|
| Ledger, transfer, loan, remittance, and FX invariants; unbalanced and negative lines rejected | M1, M2     |
| Dashboard and report totals reconcile to postings                                     | M1               |
| Duplicate imports and request retries cannot double-post                              | M1 (retries), M3 (imports) |
| Owner isolation, session, file-upload, and administrative security tests             | M0, M3           |
| Redis redelivery, worker restart, outbox replay, one Beat process, catch-up           | M2               |
| SeaweedFS lifecycle, checksum, reconciliation, private download, idempotent deletion  | M3               |
| CSV and XLSX import; PDF, TXT, JPEG, PNG, SVG processing                              | M3, M4           |
| Frankfurter metadata, outage, manual FX, decimal conversion                           | M1, M3           |
| Browser push permission, redaction, revocation, quiet hours, deep links              | M3               |
| Backup, 7/4/6 retention, deletion manifest, coordinated clean-host restore            | M1 (database), M3 (full) |
| AI citations, no-evidence, prompt injection, deletion, cross-user, provider fallback denial | M4         |
| Hybrid retrieval, LangGraph restart, interrupt, resume, stale draft, checkpoint deletion | M4            |
| Voice permission, interruption, handoff, spoken-confirmation denial, text fallback    | M5               |
| OpenAPI generation, decimal strings, idempotency hashes, concurrency, timeout recovery | M0, M1          |
| No optimistic update or persisted cache; logout closes streams                        | M0, M2, M5       |
| Compose clean-host deployment, roles, least privilege, health checks                  | M0, M3           |
| Loan golden cases and statement reconciliation                                         | M2               |
| Performance, accessibility, runbooks, restore drill, no open critical defect          | M6               |
| Local models and voice stack evaluated and registered; English corpus passes           | M4, M5           |

## Appendix A. Requirement Traceability

Each R1 row maps to the milestone that delivers it. "+" means a later milestone extends it.

| **Group**              | **Milestone**                                                                                                  |
|------------------------|----------------------------------------------------------------------------------------------------------------|
| ACC-01 to ACC-03       | M0                                                                                                             |
| SET-01, SET-02         | M1                                                                                                             |
| LED-01 to LED-09       | M1                                                                                                             |
| CUR-01, CUR-02         | M1                                                                                                             |
| FX-01 to FX-03, FX-05 to FX-07 | M1. FX-04: M3                                                                                          |
| TXN-01 to TXN-06, TXN-08 | M1. TXN-07: M3                                                                                               |
| IMP-01 to IMP-07, IMP-09, IMP-10 | M3                                                                                                   |
| SUB-01 to SUB-06       | M2                                                                                                             |
| ANA-01, ANA-02         | M1                                                                                                             |
| BUD-01 to BUD-03       | M2                                                                                                             |
| SAV-01 to SAV-04, SAV-06 | M2                                                                                                           |
| LON-01 to LON-06, LON-08 to LON-10 | M2                                                                                                 |
| REM-01 to REM-05, REM-07 | M2. REM-06: M3                                                                                               |
| DSH-01, DSH-02, DSH-05, DSH-06 | M1. DSH-03, DSH-04: M2                                                                                 |
| RPT-01                 | M2                                                                                                             |
| RPT-02, RPT-03         | M1 (+M3 summary exports)                                                                                       |
| AI-01 to AI-12         | M4                                                                                                             |
| NOT-01 to NOT-06       | M2                                                                                                             |
| NOT-07, NOT-09, NOT-10 | M3                                                                                                             |
| NOT-11                 | M2 (in-app), M3 (push)                                                                                         |
| DAT-01, DAT-03         | M3                                                                                                             |
| DAT-02                 | M1 (database), M3 (coordinated)                                                                                |
| DAT-04                 | M2 (logs), M3 (files), M4 (AI history)                                                                         |
| AUD-01                 | M0 (sign-in, access), M1 (posting, reversal, export), M3 (import, deletion)                                     |
| AUD-02                 | M0                                                                                                             |
| DAY-01 to DAY-06       | M2 (+M3 import duplicates)                                                                                     |
| ONB-01, ONB-02         | M4                                                                                                             |
| CAP-01, CAP-03 to CAP-08 | M4. CAP-02: M5                                                                                               |
| BIL-01 to BIL-06       | M2                                                                                                             |
| REC-01, REC-03 to REC-05 | M3                                                                                                           |
| REC-02, REC-07, REC-08 | M4                                                                                                             |
| REC-06                 | M3 (TXT, PDF text, SVG), M4 (OCR)                                                                              |
| BR-01 to BR-12         | M1                                                                                                             |
| JRN-01 to JRN-12       | M1 (JRN-10 nightly: M2)                                                                                        |
| GEO-01 to GEO-06       | M1                                                                                                             |
| GEO-07                 | M1 (backup region), then each service activation                                                               |
| GEO-08, GEO-10         | M3                                                                                                             |
| GEO-09                 | M1 (manual override, reversal reuse), M3 (reference rates)                                                     |
| OBJ-01 to OBJ-07, OBJ-09 to OBJ-11 | M3                                                                                                 |
| OBJ-08                 | M4                                                                                                             |
| OBJ-12                 | M5                                                                                                             |
| RET-01, RET-06         | M2                                                                                                             |
| RET-02, RET-04, RET-07 | M3                                                                                                             |
| RET-03, RET-05         | M4                                                                                                             |
| JOB-01, JOB-02         | M1 (outbox writes), M2                                                                                         |
| JOB-03 to JOB-12       | M2                                                                                                             |
| FRE-01 to FRE-03, FRE-05, FRE-06 | M0                                                                                                   |
| FRE-04, FRE-07         | M1                                                                                                             |
| FRE-08, FRE-10         | M2 (events), M4 (AI runs)                                                                                      |
| FRE-09, FRE-12         | M5                                                                                                             |
| FRE-11                 | M0 (session), M2 (SSE), M5 (WebRTC)                                                                            |
| CMP-01 to CMP-07       | M0 (core subset), extended by each milestone's services                                                        |
| CMP-08                 | M6                                                                                                             |
| CMP-09                 | M0 (+M6)                                                                                                       |
| CMP-10                 | M5                                                                                                             |
| RCV-03, RCV-09, RCV-11 | M1 (database), M3                                                                                              |
| RCV-01, RCV-02, RCV-04 to RCV-06, RCV-12, RCV-14, RCV-15 | M3                                                                           |
| RCV-07, RCV-08, RCV-10, RCV-13 | M3 (first run), M6 (drill)                                                                             |
| PER-01 to PER-04, PER-09 | M6                                                                                                           |
| PER-05 to PER-07       | M4                                                                                                             |
| PER-08                 | M5                                                                                                             |
| SCL-01                 | M0                                                                                                             |
| SCL-02                 | M2                                                                                                             |
| SCL-03                 | M1 (+M6)                                                                                                       |
| REL-01                 | M1                                                                                                             |
| REL-02                 | M3                                                                                                             |
| REL-03, REL-07         | M2                                                                                                             |
| REL-04 to REL-06       | M6                                                                                                             |
| REL-08                 | M4                                                                                                             |
| MNT-01, MNT-03 to MNT-05 | M0 (+M6 for MNT-04)                                                                                          |
| MNT-02                 | M1                                                                                                             |
| SEC-01 to SEC-07, SEC-09 to SEC-13 | M0, extended by each milestone                                                                     |
| SEC-08                 | M3                                                                                                             |
| SEC-14                 | M4                                                                                                             |
| PRV-04 to PRV-07       | M0                                                                                                             |
| PRV-01, PRV-02, PRV-08 to PRV-14 | M4                                                                                                   |
| PRV-03                 | M5                                                                                                             |
| RAG-01 to RAG-09       | M4                                                                                                             |
| LC-01 to LC-03, LF-01 to LF-05 | M4                                                                                                     |
| AIV-01, AIV-05 to AIV-09 | M4                                                                                                           |
| AIV-02 to AIV-04       | M5                                                                                                             |
| HYR-01 to HYR-12       | M4                                                                                                             |
| LGR-01 to LGR-08       | M4                                                                                                             |
| VOI-01 to VOI-12       | M5                                                                                                             |
| EVL-01 to EVL-03, EVL-07, EVL-08 | M4                                                                                                   |
| EVL-04, EVL-05, EVL-09 | M5                                                                                                             |
| EVL-06, EVL-10         | M4 (generation, embedding, OCR), M5 (voice)                                                                    |
| UX-01 to UX-03         | M0, extended by every UI milestone (+M6 audit)                                                                 |
| UX-04 to UX-06         | M1, extended by every UI milestone                                                                             |
| UX-07                  | M5                                                                                                             |
| CON-01, CON-08         | M0                                                                                                             |
| CON-02 to CON-05, CON-07 | M1                                                                                                           |
| CON-06, CON-09         | M4                                                                                                             |
| CON-10                 | M3                                                                                                             |
| DLV-01 to DLV-07       | M0 to M6 in order                                                                                              |
| DLV-09                 | M1 (S3 cost limit), M6 (final check)                                                                           |

**Test gates.**

| **Gate**  | **Milestone**                 | **Gate**  | **Milestone**                    |
|-----------|-------------------------------|-----------|----------------------------------|
| UT-01     | M1 (+M2)                      | IT-09     | M5                               |
| UT-02     | M0 (+each UI milestone)       | IT-11     | M3                               |
| UT-03     | M2                            | IT-12     | M2                               |
| UT-04     | M4                            | IT-13     | M4                               |
| UT-05     | M0 (logs), M4 (Langfuse)      | IT-14     | M5                               |
| UT-06     | M4                            | IT-15     | M0 (core subset), M3, M6         |
| UT-07     | M1                            | IT-16     | M3                               |
| UT-08     | M4 (+M5 voice events)         | IT-17     | M2                               |
| UT-09     | M2                            | IT-18     | M1 (+M2 SSE)                     |
| IT-01     | M1                            | IT-19     | M1                               |
| IT-02     | M2                            | IT-20     | M0 (+M1 ledger, M4 providers)    |
| IT-03 to IT-06 | M4                       | IT-21     | M4 (+M5 voice)                   |
| IT-07     | M0 (harness, extended each milestone) | IT-22 | M4 (OCR), M5 (voice)         |
| IT-08     | M4 (text), M5 (voice)         | IT-23 to IT-26 | M3                          |

## Appendix B. Acceptance Scenario Ownership

The owning milestone's exit gate requires the scenario. A scenario can get partial tests earlier.

| **Milestone** | **Scenarios**                                                                                                            |
|---------------|--------------------------------------------------------------------------------------------------------------------------|
| M0            | None                                                                                                                     |
| M1 (11)       | AT-01, AT-02, AT-03, AT-04, AT-09, AT-14, AT-21, AT-22, AT-30, AT-34, AT-37                                              |
| M2 (10)       | AT-05, AT-06, AT-08, AT-20, AT-25, AT-26, AT-41, AT-42, AT-43, AT-44                                                     |
| M3 (9)        | AT-07, AT-15, AT-31, AT-35, AT-45, AT-46, AT-48, AT-50, AT-51                                                            |
| M4 (17)       | AT-10, AT-11, AT-12, AT-13, AT-16, AT-18, AT-19, AT-23, AT-24, AT-27, AT-29, AT-33, AT-36, AT-38, AT-39, AT-49, AT-52     |
| M5 (4)        | AT-17, AT-28, AT-32, AT-40                                                                                               |
| M6 (1)        | AT-47                                                                                                                    |

The M0 file `backend/tests/acceptance_map.toml` holds this table, so the AT coverage report fails only for scenarios whose milestone is complete.

## Appendix C. Delivery Calls for Owner Review

These are calls made in this document. Each one is a proposal that the owner can override.

1. **One release.** R1 only. The 12 Later rows stay out of every plan.
2. **Backup bridge (T1.7.3).** ARCHITECTURE puts the off-site database backup in M1 (AD-30) and the scheduler in M2. Until M2, a nightly host timer runs `make backup-now`. M2 replaces it with the schedule.
3. **Exports split.** The filtered transaction CSV (RPT-02) streams from the API in M1. The full data export (DAT-01) is a stored job in M3, when SeaweedFS exists.
4. **Outbound HTTP.** `platform/http` arrives in M3 with the first outbound adapter. The import ban on `httpx`, `requests`, and `urllib.request` (SR-18) is active from M0.
5. **Metrics.** The Prometheus endpoint arrives in M2, when queues and jobs give it something to measure.
6. **Security notices.** In M0, sign-in and credential changes write audit events. M2 turns them into security notices (NOT-04).
7. **Sign-in design (M0).**
   - The instance has exactly one owner, enforced in the database.
   - Reads before a session exists go only through `SECURITY DEFINER` functions.
   - The CSRF token is an HMAC of the session token. This binds it to the session without storing it.
   - The sign-in route has an Origin check but no CSRF token, because no session exists yet.
8. **New error types.** The AD-18 model gains `Unauthenticated` (401), `StepUpRequired` (401), and `Forbidden` (403, only for CSRF and Origin failures).
9. **Throttling.**
   - Every failed sign-in counts, whatever login name was typed.
   - The first 5 failures in 15 minutes are free.
   - After that, the delay doubles from 1 second, up to 15 minutes.
10. **Credentials.**
    - Passwords are 12 to 1,024 characters, normalised to NFKC.
    - TOTP uses SHA-1, 6 digits, a 30-second step, and a window of one step either side. A used step cannot be used again.
    - Step-up lasts 5 minutes.
11. **Tooling.** GitHub Actions for CI, mypy strict for Python types, and code-based routes for TanStack Router, so that the `/_design` path needs no escaping.
12. **Plan location.** Executable plans live in `documents/plans/`, next to the other project documents.
13. **Calls added during the M0 build.** Each is a proposal that the owner can override. The decision-log rows are in ARCHITECTURE section 3.
    - AD-35 to AD-38 (ADRs 0002 to 0005): the credential-version guard, secret files at mode `0640` read through the host group (this replaces the approved `0600` rule), image provenance, and the correlation-ID context isolation.
    - The Content-Security-Policy stays strict. Two libraries are patched so that they inject no `<style>` element (ADR 0001).
    - The Caddy exception for CVE-2026-78661 is approved until 2027-01-09. `make scan` and the CI `security` job fail from that day.
    - Session timeouts are 30 minutes idle and 12 hours absolute. The owner has not confirmed them.
14. **Open owner decisions after M0.** None of them blocks the M0 merge on a loopback-only host.
    - **Lost authenticator.** A recovery-code sign-in cannot pass step-up, so the owner cannot re-enrol the authenticator, regenerate codes, or change the password. A `kanakku-cli reset-totp` command is the recommended fix. Decide before M1 holds real data.
    - **Sign-out the API did not confirm.** Keep the silent local sign-out, or show a notice and retry once.
    - **One 401 code for two cases.** A wrong credential and an ended session have the same code, so the web app cannot tell them apart. A backend code split fixes it.
    - **Before the host is reachable beyond loopback (Phase 2).** Cap the concurrent Argon2 checks, cap the request body on `/api/v1/auth/*`, and note that failed sign-ins from any client can hold the owner at the longest wait.
    - **M1 entry conditions.** Close the Compose policy blind spots (`user "00"`, group 0, unconfined seccomp, host namespaces, the Docker socket, device mounts). Add a `Cache-Control: no-store` rule for API responses. Add a guard for the `public` schema. Revoke execute from `public` in the migration that creates each `ledger.post*` function. Add a default error and not-found page to the web app.
