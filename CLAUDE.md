# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository state

Kanakkupilla is a single-user personal finance web app. It covers a multi-currency double-entry ledger, planning, loans, remittances, documents, and AI-assisted questions and capture. **No code exists yet.** The design lives in `documents/`:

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

None exist yet. The planned interface is the `make` targets in ARCHITECTURE §14.1 and TEST.md §7, such as `make ci`, `make test-unit`, `make test-int`, and `make test-at ID=AT-07`. Milestone M0 creates them. Do not invent other commands.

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
