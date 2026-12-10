# Kanakkupilla Testing

| **Item**   | **Value**                                                              |
|------------|------------------------------------------------------------------------|
| Status     | Approved by the owner                                                  |
| Version    | 1.0                                                                    |
| Date       | 10 December 2026                                                       |
| Based on   | [PRD.md](PRD.md) 0.7 (Section 14), [ARCHITECTURE.md](ARCHITECTURE.md) 1.0 (Section 15) |

This document is about testing:

- **How we test.** Sections 1 and 2.
- **Which tests a change needs.** Section 3.
- **How tests are written.** Sections 4 and 5.
- **How PRD acceptance scenarios map to tests.** Section 6.

The PRD sets the release gates (UT-xx, IT-xx, AT-xx). The architecture sets the folder layout. **No test commands exist yet.** Milestone M0 must provide the `make` targets in Section 7.

## 1. Principles

1. **Test behaviour through public interfaces.** Use a module's `public/` functions or the HTTP API, not private helpers.
2. **Write the failing test first** for domain rules (money, FX, recurrence, loans) and for every bug fix. A bug fix includes a test that fails without the fix.
3. **Money, ledger, security, and isolation tests are never skipped, marked `xfail`, or quarantined.** Fix them, or the build stays red.
4. **Use real infrastructure in integration tests.** Never mock PostgreSQL, Redis, Celery, or SeaweedFS there. Celery eager mode alone is not enough (IT-02).
5. **Fake only at adapter boundaries:** inference, Frankfurter, Web Push, voice, and the clock. Fakes implement the same interface as the real adapter.
6. **No network.** Unit tests have no I/O at all. Integration tests reach only the test stack, and an outbound-request guard fails the test on any other call.
7. **Synthetic data only** (PRD 14.4). Real financial data never enters a test, fixture, or shared environment.
8. **Coverage is not a gate.** Reviewers check that behaviour and failure paths are covered (PRD 14.2).

## 2. Test Levels

| **Level**    | **Folder**                                            | **Scope and allowed I/O**                                                    | **When it runs**                    |
|--------------|-------------------------------------------------------|------------------------------------------------------------------------------|-------------------------------------|
| Unit         | `backend/tests/unit`, `apps/web/src/**/*.test.ts(x)`   | Pure logic. No database, network, or model. Fake clock.                      | Every commit                        |
| Property     | `backend/tests/property`                              | Hypothesis invariants for money, FX, recurrence, and postings.               | Every commit (200 examples). Nightly (2,000). |
| Integration  | `backend/tests/integration`                           | Real PostgreSQL, Redis, Celery, SeaweedFS, and ClamAV from `compose.test.yaml`. Fake inference. | Every change     |
| Contract     | `backend/tests/contract`                              | OpenAPI snapshot, generated-client drift, Schemathesis.                       | Every change                        |
| AI evaluation | `backend/tests/ai_eval`                              | Versioned synthetic sets. Fake models in CI. Local models in a separate run (IT-06). | CI with fakes. Local models weekly and before release. |
| End-to-end   | `apps/web/e2e`                                        | Playwright and axe-core against the full stack with seeded synthetic data.   | Main branch and before release      |
| Recovery     | `backend/tests/recovery`                              | Backup, restore, deletion manifest, retention (IT-16, IT-23).                | Before release, and in quarterly drills (RCV-13) |
| Performance  | `backend/tests/perf`                                  | Reference workload (PRD 9.1) on the reference hardware (AT-47).              | Manually, before release            |

## 3. Which Tests a Change Needs

| **Change**                                       | **Required tests**                                                                                                     |
|--------------------------------------------------|------------------------------------------------------------------------------------------------------------------------|
| A rule in `kernel/` or `domain/` (money, FX, recurrence, loans, splits) | Unit and property tests. Golden cases for any formula (Section 5.3).                         |
| A command (write use case)                       | Unit test of its domain part. Integration test of:<ul><li>commit and rollback</li><li>idempotent replay and changed-body rejection</li><li>owner isolation</li><li>audit, job, and outbox written in the same transaction</li></ul> |
| A query or report                                | Integration test on a fixture ledger. Totals must reconcile to source lines. An `EXPLAIN` check for list queries (SCL-03). |
| An API route                                     | Contract snapshot. Integration tests for success and the error shapes (`422`, `404`, `409`, `428`).                    |
| A migration                                      | Upgrade from the previous head on a populated database. The forced-RLS and grant tests pass.                           |
| A job or task                                    | Unit test of the decision logic with fakes. Integration tests:<ul><li>the same job delivered twice gives one effect</li><li>a crash before acknowledgement</li><li>lease expiry</li></ul> |
| A parser or document route                       | Unit tests with normal and hostile fixtures (AT-48, AT-49).                                                            |
| An AI graph, tool, or prompt                     | Unit test with a fake model (deterministic). Update the evaluation set when behaviour changes.                         |
| A frontend component                             | Vitest and React Testing Library: keyboard use, error messages, currency display.                                      |
| A design token or UI component style             | The token contrast test passes. The `/_design` visual snapshots are reviewed ([DESIGN.md Section 16](DESIGN.md#16-enforcement)). |
| A critical user flow                             | Playwright test with an axe check.                                                                                     |
| A security control                               | A negative test that shows the attack fails ([SECURITY.md Section 7](SECURITY.md#7-security-tests)).                   |
| An acceptance scenario (AT-xx)                   | The test at the level in Section 6, tagged with its ID (Section 4.3).                                                  |

## 4. Conventions

### 4.1 Python

- **Name and structure.** Name tests `test_<behaviour>_<condition>`. One behaviour per test, in the order arrange, act, assert.
- **Shared fixtures:**
  - `clock`: fixed and time-zone aware.
  - `principal`: the owner context.
  - `uow`: a unit of work.
  - Factories in `backend/tests/factories`. Factories build valid commands and postings through the domain builders, never with raw SQL inserts.
- **Integration tests connect as the runtime role the code uses in production** (`kanakku_api`, `kanakku_ai`, `kanakku_worker`, and so on), never as the migrator or a superuser. That is how grants and RLS get tested.
- **Isolation (IT-07).**
  - Each pytest-xdist worker gets its own database, cloned from a migrated template (`CREATE DATABASE ... TEMPLATE`).
  - Each worker also gets its own Celery queue names and its own SeaweedFS bucket prefix.
  - A test whose code commits on its own cleans up through a migrator-role fixture.
- **Money assertions.** Compare `Decimal("10.00")` built from strings, and check the currency too. Never compare floats.
- **Time.** Freeze it with the injectable clock. Time-zone tests use real zones with different DST rules:
  - `Asia/Kolkata`: no DST.
  - `Europe/London` and `America/New_York`: DST.
  - `Australia/Lord_Howe`: 30-minute DST.

### 4.2 TypeScript

- Query by role and label first, so tests check accessibility too.
- No snapshots of large component trees.
- Mock the API in component tests with MSW, using the generated types. Mocked responses must match the contract.
- Playwright: use test IDs only where no accessible name exists. Run axe on every route a test visits.

### 4.3 Acceptance tags

- Tag every acceptance test with its PRD ID:
  - Python: `@pytest.mark.at("AT-07")`
  - Playwright: `@AT-07` in the test title
- `make test-at ID=AT-07` runs one scenario.
- A CI report lists every AT ID that has no tagged test. PRD Section 18 requires passing acceptance tests for all Must requirements.

## 5. Test Data

### 5.1 Synthetic data

- `make seed` loads a deterministic synthetic dataset for development and end-to-end tests.
- `backend/tests/perf/generate.py` builds the PRD 9.1 reference workload: 50 accounts, 100,000 postings, 2,000 documents, 40,000 chunks, and five years of FX rates. A separate 10,000-row import file comes with it.

### 5.2 Fixed edge cases (PRD 14.4)

Keep fixed cases for:

- **Currency minor units:** JPY (0), USD (2), KWD (3), CLF (4).
- **Calendar edges:** leap day, the 29th to 31st in short months, DST gaps and overlaps.
- **Ledger edges:** reversals after a rate change, rounding residuals, *FX cost* lines, multi-line splits in a foreign currency.

### 5.3 Golden cases

- Golden cases live in `backend/tests/golden/*.json` and cover:
  - loans: amortized, interest-only, custom, rate changes, extra payments
  - FX conversions
  - recurrence
- Each case records where its expected values came from: a spreadsheet or a hand calculation. **The code under test never generates golden values.** The owner reviews each new golden case.

### 5.4 Hostile corpus

`backend/tests/fixtures/hostile/` holds:

- XLSX files with formulas, external links, and macros (including a renamed `.xlsm`)
- SVG files with a script and with an external `href`
- a PDF with JavaScript
- a zip bomb
- files whose extension does not match their content
- files over the size limits

### 5.5 AI evaluation sets

- Store sets in `backend/tests/ai_eval/datasets/<name>/v<N>/`.
- Each version records its model, prompt, tool, and embedding versions (LF-04).
- The sets cover the PRD 11.8 cases: known totals, mixed currencies, missing FX, date filters, no evidence, bad citations, prompt injection, source deletion, cross-user access.

## 6. Acceptance Scenario Map (PRD 14.3)

| **AT IDs**                                    | **Level**                               | **Planned location**                                  |
|-----------------------------------------------|-----------------------------------------|-------------------------------------------------------|
| AT-01 to AT-06, AT-21, AT-34                  | Integration plus property               | `integration/ledger/`, `property/test_ledger.py`      |
| AT-07, AT-48                                  | Integration                             | `integration/imports/`                                |
| AT-08                                         | Unit plus property                      | `unit/kernel/test_recurrence.py`, `property/`         |
| AT-09, AT-20, AT-37, AT-50                    | Integration                             | `integration/reporting/`, `integration/currency/`     |
| AT-10, AT-11, AT-12, AT-16, AT-18             | AI evaluation plus integration          | `ai_eval/`, `integration/assistant/`                  |
| AT-13, AT-23, AT-24, AT-27, AT-35, AT-39, AT-49 | Integration                           | `integration/documents/`                              |
| AT-14, AT-19, AT-29, AT-30                    | Integration                             | `integration/api/`, `integration/drafts/`             |
| AT-15, AT-31, AT-45, AT-46                    | Recovery                                | `recovery/`                                           |
| AT-17, AT-28, AT-40                           | End-to-end with simulated finalized voice events, plus AI evaluation | `apps/web/e2e/voice/`, `ai_eval/` |
| AT-22                                         | Integration, as the runtime role         | `integration/db/`                                     |
| AT-25, AT-26                                  | Integration                             | `integration/jobs/`                                   |
| AT-32                                         | End-to-end                              | `apps/web/e2e/session/`                               |
| AT-33, AT-38, AT-52                           | Integration with the outbound-request guard | `integration/assistant/gateway/`                  |
| AT-36                                         | End-to-end plus integration             | `apps/web/e2e/setup/`, `integration/assistant/`       |
| AT-41 to AT-44                                | Unit (golden) plus integration           | `unit/debt/`, `integration/debt/`                     |
| AT-47                                         | Performance                             | `perf/`                                               |
| AT-51                                         | Integration plus end-to-end              | `integration/notifications/`, `apps/web/e2e/push/`    |

## 7. Commands (planned; M0 creates them)

| **Target**                         | **Runs**                                              |
|------------------------------------|-------------------------------------------------------|
| `make test-unit`                   | Backend and web unit tests                            |
| `make test-property`               | Hypothesis tests (`HYPOTHESIS_PROFILE=nightly` for 2,000 examples) |
| `make test-int`                    | Starts `compose.test.yaml`, runs integration tests, stops the stack |
| `make test-contract`               | OpenAPI snapshot, client drift, Schemathesis           |
| `make test-ai`                     | AI evaluation with fake models (`MODEL=local` for local models) |
| `make test-e2e`                    | Playwright with axe                                   |
| `make test-recovery`, `make test-perf` | Recovery drills and performance runs              |
| `make test-at ID=AT-07`            | One acceptance scenario at any level                  |
| `make ci`                          | All CI gates in order (ARCHITECTURE Section 15)       |

To run a single test:

- Python: `uv run pytest backend/tests/unit/ledger/test_reversal.py::test_reversal_reuses_fx_evidence`
- Web: `pnpm --filter web exec vitest run src/features/ledger/Amount.test.tsx -t "formats JPY"`

## 8. Definition of Done for Tests

- The tests that Section 3 requires exist and pass.
- Failure paths are tested where they apply: invalid input, conflicts, timeouts, and a dependency being down.
- No new `skip` or `xfail` without a linked issue and an expiry date. Rule 3 in Section 1 still applies.
- Acceptance tests carry their AT tag.
- The evaluation set is updated when AI behaviour changed.
- `make ci` passes locally before the change is pushed.
