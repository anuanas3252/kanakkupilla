# Kanakkupilla Code Review

| **Item**   | **Value**                                                              |
|------------|------------------------------------------------------------------------|
| Status     | Approved by the owner                                                  |
| Version    | 1.0                                                                    |
| Date       | 10 December 2026                                                       |
| Based on   | [PRD.md](PRD.md) 0.7, [ARCHITECTURE.md](ARCHITECTURE.md) 1.0, [SECURITY.md](SECURITY.md) 1.0, [TEST.md](TEST.md) 1.0, [DESIGN.md](DESIGN.md) 1.1 |

Use this checklist to review any change: as the owner, as a reviewer agent, or as a self-review before you commit. It cites rules and does not restate them:

- PRD IDs, such as `LED-04`
- architecture decisions, such as `AD-10`
- security rules, such as `SR-01`
- design rules, such as `DS-03`
- test requirements, such as `TEST §3`

## 1. How to Review

1. Read the change description, then the PRD and ARCHITECTURE sections it touches.
2. Read the whole diff. Then read the callers and tests of the changed code.
3. Confirm that `make ci` passed.
4. Check Section 3 (blockers) first, then the area checklists in Section 4 for every area the change touches. Run the searches in Section 5.
5. Report only findings you have verified, in the Section 6 format. If nothing is wrong, say "no findings".

## 2. Severity

| **Severity** | **Meaning**                                                                                 | **Merge**                                         |
|--------------|---------------------------------------------------------------------------------------------|---------------------------------------------------|
| Blocker      | Breaks money correctness, security, privacy, or an invariant, or can lose data.             | No.                                               |
| Major        | A bug, a missing required test, or a broken rule that does not threaten money or security.  | Fix first, unless the owner accepts it with an expiry date. |
| Minor        | Maintainability, clarity, or small performance issues.                                      | Fix now or in a tracked follow-up.                |
| Nit          | Style that the linters do not catch.                                                        | Optional.                                         |

## 3. Blockers: Check Every Change

**Money**

- [ ] No binary floating point anywhere in a money path: Python `float`, JSON numbers, JavaScript `Number`, `parseFloat`, or `toFixed` arithmetic (BR-01, BR-08).
- [ ] Rounding happens only at the posting boundary, through `kernel/money` (FX-07).
- [ ] Ledger writes go only through `ledger.post*`. Posted rows are never updated or deleted. Corrections are a reversal plus a new posting (AD-10, LED-04, AD-31).
- [ ] Reversals reuse the stored values and FX evidence (BR-11).
- [ ] The posting, idempotency result, audit event, job, and outbox event commit in one transaction (JRN-12).
- [ ] Retryable writes require an `Idempotency-Key` and use the shared store (CON-03).
- [ ] Business formulas live once, in `domain/` or `kernel/`, never in the UI, routers, or tasks (MNT-02).
- [ ] Label edits (category, payee, note, tags) write history. They never change amounts, accounts, dates, or currencies (AD-33).

**Security and privacy**

- [ ] Owner scope comes from the `Principal` only (SR-01).
- [ ] New owned tables have forced RLS in the same migration (SR-02).
- [ ] Routes are authenticated by default (SR-03). State-changing routes pass CSRF and Origin checks (SR-05).
- [ ] No new grants on immutable tables. No new superuser, table-owner, or `BYPASSRLS` runtime roles (SR-06, SR-09).
- [ ] Bound SQL parameters only (SR-07).
- [ ] Outbound calls only through `platform/http`. No new provider without registry approval (SR-18, SR-19).
- [ ] No sensitive values in logs, push payloads, analytics, or error responses (SR-20, SR-21, SR-31).
- [ ] Untrusted text renders as text. No sensitive data in browser storage or URLs (SR-22, SR-23).
- [ ] No secrets in code, images, or bundles (SR-10).

**Data safety**

- [ ] Migrations are forward-only. Destructive steps use expand-and-contract. Data migrations are idempotent (ARCHITECTURE 7.9, CMP-06).
- [ ] Deletion removes a source from retrieval first, then chunks, then objects (OBJ-10).
- [ ] Nothing weakens backup, restore, or the deletion manifest (ARCHITECTURE 14.4).

**AI safety**

- [ ] The AI service has no path to post money (SR-28, AI-06).
- [ ] Numbers in answers come only from tool-result slots. Citations are validated (AD-12, HYR-10).
- [ ] An edit creates a new draft version. Confirmation binds to the exact version (AIV-06).

## 4. Area Checklists

### 4.1 Structure and boundaries

- [ ] Code sits in the right module (ARCHITECTURE 6.1) and the right layer (6.2).
- [ ] Modules call each other only through `<module>.public`. import-linter passes with no new ignore rules (6.3).
- [ ] Shared needs reuse `kernel/` or `platform/` (6.4) instead of a new copy.
- [ ] `langchain`, `langgraph`, and `langfuse` appear only in `assistant` (LC-01).
- [ ] Frontend features do not import each other's internals (ARCHITECTURE 10.2).

### 4.2 Commands and transactions

- [ ] Each command uses exactly one unit of work. Repositories never commit.
- [ ] No call to an external service runs inside a database transaction. Make the call before the transaction, or queue a job.
- [ ] Editable records require `If-Match` and return `428` without it (CON-05).
- [ ] Domain code raises typed errors and contains no HTTP concerns (AD-18).

### 4.3 Queries and performance

- [ ] Lists use keyset pagination with a maximum page size (CON-04).
- [ ] New query paths have supporting indexes. Core list queries have an `EXPLAIN` test (SCL-03).
- [ ] No N+1 queries. Aggregation happens in SQL.
- [ ] No unbounded result sets. Statement timeouts are respected (ARCHITECTURE 12.2).

### 4.4 API contract

- [ ] Paths are versioned. Responses use problem details. Money is a decimal string, with ISO codes (AD-18, CON-01, CON-02).
- [ ] OpenAPI and the generated client are regenerated in the same change (CON-08).
- [ ] Another owner's record returns `404` (SR-04).

### 4.5 Migrations and database

- [ ] Each owned table gets its RLS policy and grants in the same migration (SR-02).
- [ ] Invariants are database constraints: checks, foreign keys with an explicit `ON DELETE`, and unique keys (PRD 7.2).
- [ ] `SECURITY DEFINER` functions set `search_path` and validate their arguments (SR-08).
- [ ] The migration was tested by upgrading from the previous head with data present (TEST §3).

### 4.6 Jobs and background work

- [ ] Payloads hold IDs and versions only (JOB-02).
- [ ] Running the handler twice gives one durable effect, and a test proves it (JOB-04, JOB-05).
- [ ] Errors are classified as retryable, permanent, or uncertain (JOB-06).
- [ ] Each job sets a time limit and uses the right queue (JOB-07).
- [ ] Tasks never post money (AD-14). Interactive AI never waits on Celery (JOB-08).

### 4.7 Reliability

- [ ] Every outbound call has a timeout and bounded retries, through `platform/http` (ARCHITECTURE 12.2).
- [ ] No bare `except:`, and no swallowed exceptions. Each error is logged once, with its correlation ID.
- [ ] When a dependency is down, behaviour matches the degradation matrix (ARCHITECTURE 12.3).

### 4.8 Frontend

- [ ] Server data comes through TanStack Query and the generated client. Zustand holds no authoritative financial data (FRE-01, FRE-02).
- [ ] No optimistic financial updates. Queries are invalidated after success (FRE-07, FRE-10).
- [ ] Filters, sort, and paging live in URL state, with no private data in the URL (FRE-04).
- [ ] Retries reuse the same idempotency key (ARCHITECTURE 10.3).
- [ ] Original amount, converted amount, and FX basis appear together (PRD 12.2).
- [ ] Labels, keyboard use, visible focus, and error associations work. Charts have text summaries (UX-02 to UX-05).
- [ ] UI follows DESIGN.md: tokens only, ember only for what DESIGN 5.2 lists, status with icon and label, money through `MoneyAmount`, charts per DESIGN 10, INR in Indian grouping and every other currency in Western grouping (DS-01 to DS-21).

### 4.9 AI

- [ ] Model calls go through the gateway with a registered purpose (SR-25).
- [ ] New tools take fixed arguments, take the owner from the `Principal`, are read-only, and store their results (SR-27, HYR-09).
- [ ] Graph changes have transition tests. The graph version is bumped when the state shape changes (ARCHITECTURE 9.2).
- [ ] The evaluation set is updated. CI makes no live model calls (UT-04, IT-06).
- [ ] Langfuse capture is redacted (LF-02).

### 4.10 Tests

- [ ] The tests TEST §3 requires are present, including failure paths.
- [ ] Integration tests connect as runtime roles, not as the migrator (TEST §4.1).
- [ ] Acceptance tests carry AT tags (TEST §4.3).
- [ ] No new `skip` or `xfail` on money, security, or isolation tests (TEST §1).

### 4.11 Documentation

- [ ] Any new architecture decision has an ADR in `documents/adr/` and a row in the ARCHITECTURE decision log.
- [ ] Any change in behaviour is reflected in the PRD or ARCHITECTURE, with the version history updated.
- [ ] CLAUDE.md is updated when commands or core rules change.

## 5. Red-Flag Searches

Run these searches on the changed files. Each hit is not automatically a defect, but it needs a reason.

| **Pattern**                                                         | **Why**                          |
|---------------------------------------------------------------------|----------------------------------|
| `float(`, `: float`, `parse_float` in backend money code            | BR-01                            |
| `Number(`, `parseFloat(`, `.toFixed(`, `+amount` in web money code   | BR-08                            |
| `text(f"`, `execute(f"`, `" % (`, string concatenation around SQL   | SR-07                            |
| `import httpx`, `import requests`, `urllib.request` outside `platform/http` | SR-18                    |
| `owner_id` read from a request body, path, query, or tool argument  | SR-01                            |
| `GRANT UPDATE`, `GRANT DELETE`, `BYPASSRLS`, `SECURITY DEFINER`     | SR-06, SR-08, SR-09              |
| `dangerouslySetInnerHTML`, `innerHTML`                              | SR-22                            |
| `#` hex, `rgb(`, `hsl(`, `oklch(`, `bg-[#`, `dark:` in web code outside `theme.css` | DS-01, DS-02          |
| `recharts`, `@radix-ui/` imported outside `shared/ui`               | DS-19                            |
| `toLocaleString(`, `Intl.NumberFormat(` or `.toFixed(` in web code outside `shared/money` | DS-09, DS-21 |
| `localStorage`, `sessionStorage`, `indexedDB`, `caches.open`        | SR-23                            |
| `except:` or `except Exception:` followed by `pass`                 | ARCHITECTURE 12.1                |
| `print(` in backend code                                            | Structured logging only          |
| `time.sleep(` in a request path                                     | Performance                      |
| `langchain`, `langgraph`, `langfuse` outside `assistant`            | LC-01                            |
| `pytest.mark.skip`, `xfail`, `test.skip`, `.only(`                  | TEST §1                          |
| `TODO`, `FIXME` without an issue reference                          | Maintainability                  |

## 6. Reporting Findings

Report each finding like this:

```
[Blocker] backend/src/kanakku/modules/imports/router.py:42 (SR-01)
What: the commit route reads owner_id from the request body.
Failure: a crafted body sets another owner_id. The unit of work then runs with that
         owner, so RLS scopes the writes to the wrong owner.
Fix: use principal.owner_id and remove the field from the request model.
```

- Each finding states its severity, file and line, rule ID, what is wrong, a concrete failure scenario, and the fix.
- Order findings from most to least severe.
- Do not report a style issue that a linter already enforces.

## 7. Self-Review Before Commit

- [ ] `make ci` passes locally.
- [ ] The diff has no secrets, debug output, commented-out code, or unrelated changes.
- [ ] The tests TEST §3 requires are included.
- [ ] Documentation is updated where Section 4.11 requires it.
- [ ] The commit message explains *why*, not only what.
