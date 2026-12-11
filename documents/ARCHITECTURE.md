# Kanakkupilla Architecture

| **Item**   | **Value**                                    |
|------------|----------------------------------------------|
| Status     | Approved by the owner                        |
| Version    | 1.0                                          |
| Date       | 10 December 2026                             |
| Based on   | [PRD.md](PRD.md) version 0.7                 |
| Owner      | The user                                     |

**How to use this document.** The PRD states what must be true. This document states how the system is built. IDs such as `LED-03` point to PRD requirements. IDs such as `AD-04` point to the decision log in Section 3 of this document. If this document and the PRD disagree, the PRD wins until both are updated together.

Decision source labels:

- **(owner)**: the owner decided it in the design discussion.
- **(architect)**: an architect call. The owner can override it.

## Contents

1. [Context and Quality Goals](#1-context-and-quality-goals)
2. [Scope Decisions](#2-scope-decisions)
3. [Decision Log](#3-decision-log)
4. [System Overview](#4-system-overview)
5. [Repository Layout](#5-repository-layout)
6. [Backend Structure](#6-backend-structure)
7. [Data Architecture](#7-data-architecture)
8. [Key Flows](#8-key-flows)
9. [AI Service](#9-ai-service)
10. [Frontend](#10-frontend)
11. [Security Architecture](#11-security-architecture)
12. [Reliability and Error Handling](#12-reliability-and-error-handling)
13. [Performance](#13-performance)
14. [Deployment and Operations](#14-deployment-and-operations)
15. [Testing Architecture](#15-testing-architecture)
16. [Build Order](#16-build-order)
17. [Open Items and Required PRD Changes](#17-open-items-and-required-prd-changes)

---

## 1. Context and Quality Goals

Kanakkupilla is a personal finance system for **one person**, the owner. It keeps a multi-currency double-entry ledger, plans bills, savings and loans, stores documents, and adds AI-assisted questions and capture. Every financial change passes through one checked write path.

It is hosted in two phases (AD-03):

1. **Phase 1:** the owner's laptop. No network exposure.
2. **Phase 2:** an always-on home machine reached through a private VPN. Still no public internet exposure.

### 1.1 Quality goals in priority order

When two goals conflict, the higher goal wins. The order is an architect call. Money correctness comes from the PRD principles (Section 1.5) and is not negotiable.

| **Rank** | **Goal**                         | **What it means here**                                                                                                  |
|----------|----------------------------------|-------------------------------------------------------------------------------------------------------------------------|
| 0        | Money correctness                | Balanced ledger enforced in PostgreSQL, fixed-point decimals, reversals instead of edits, traceable FX.                   |
| 1        | Security                         | No public exposure. Least-privilege processes and database roles. Row-level owner isolation. Local AI by default.         |
| 2        | Reliability                      | Short downtime, no hung requests, contained failures, durable jobs, tested restore. ("Maximum runtime should be reduced.") |
| 3        | Maintainability and modularity   | One module per business area, enforced boundaries, one implementation of each shared rule (DRY).                          |
| 4        | Performance                      | PRD budgets (PER-01 to PER-09) on modest hardware. AI work never slows money work.                                        |
| 5        | Scalability                      | The four growth paths in Section 2.3. Not multiple users.                                                                 |

## 2. Scope Decisions

### 2.1 Goals

- Deliver PRD R1 on a single host with Docker Compose.
- Keep the code easy to change: clear modules, shared rules in one place, generated API contracts.
- Make the laptop-to-home-server move a configuration change plus a backup restore.

### 2.2 Non-goals (owner)

- More than one user. Household sharing and a public service are **dropped**, not deferred (AD-01). The PRD needs an update (Section 17.2).
- Exposure to the public internet in either phase.
- High availability, multiple API instances, load balancers, read replicas, Kubernetes, sharding, or per-tenant isolation.
- Splitting modules into separate services without a measured need (PRD Section 16, "Early service split").

### 2.3 What scalability means for this system (owner: all four approved)

| **Growth path**            | **What we build now**                                                                                                      |
|----------------------------|-----------------------------------------------------------------------------------------------------------------------------|
| Years of data              | Indexed, paginated queries. Rebuildable summaries. `financial_date` on journal lines so time partitioning is possible later. |
| Better AI hardware         | Inference runs as separate HTTP services. Moving to a GPU machine is a base-URL change (AD-05).                              |
| Model changes              | Every vector records its model. A new model builds a new index version next to the old one (Section 7.6).                   |
| A second client (Flutter)  | Versioned `/api/v1` contract and a generated client. No business rules in clients.                                          |

### 2.4 Anti-goals (failure even if it "works")

- Any path that posts money without the FastAPI ledger command.
- A binary floating-point number anywhere in a money path.
- An AI answer that shows a number that a tool result does not back.
- Private data that leaves the host without an explicit, registered approval.
- A finance feature that stops working because AI, OCR, FX, or Langfuse is down.

## 3. Decision Log

| **ID** | **Decision**                                                                                                                     | **By**    | **Reason**                                                                                       |
|--------|----------------------------------------------------------------------------------------------------------------------------------|-----------|--------------------------------------------------------------------------------------------------|
| AD-01  | Single user only. Household sharing and public multi-tenant service are dropped.                                                  | owner     | Personal system. Removes tenancy design.                                                         |
| AD-02  | Keep `owner_id` on every owned row and enforce it with PostgreSQL row-level security (RLS).                                       | architect | PRD requires owner checks (SEC-01, PRV-04). RLS makes isolation hold even when code has a bug.    |
| AD-03  | Phase 1 on a laptop bound to loopback. Phase 2 on a home machine over a private VPN. No public exposure.                         | owner     | Strongest security for the least work.                                                           |
| AD-04  | One Python package with several entrypoints. CI-enforced import boundaries.                                                       | owner     | Simple for one developer. Can graduate to per-module packages later.                              |
| AD-05  | Model inference (LLM, embeddings, OCR) runs in separate OpenAI-compatible HTTP servers behind a gateway.                           | architect | Reference laptop cannot carry all models. The move to a GPU host is a configuration change.        |
| AD-06  | Compose profiles: finance core runs alone. `ai`, `obs`, and `voice` are optional profiles.                                         | architect | Finance stays fast and available without AI (PRV-12).                                            |
| AD-07  | Caddy edge proxy with HTTPS from day one.                                                                                         | architect | Cookies, CSRF, and microphone rules behave the same in both phases.                               |
| AD-08  | Synchronous SQLAlchemy 2 with psycopg 3 for all database access. Async only at streaming edges.                                   | architect | One repository style shared by API, AI, and workers (DRY). Ample speed for one user.              |
| AD-09  | One PostgreSQL schema per module.                                                                                                 | architect | Visible boundaries and simple per-role grants.                                                    |
| AD-10  | Postings are written only through a `SECURITY DEFINER` function, with a deferred balance trigger as a second check.              | architect | Satisfies JRN-05 and AT-22 at the database boundary.                                              |
| AD-11  | Account balances are computed from journal lines on read. Only history (net worth) uses rebuildable snapshots.                    | architect | No cache to drift. Fast enough at the reference workload.                                         |
| AD-12  | AI answers place numbers in slots that the server fills from tool results.                                                        | architect | Enforces AI-03 and HYR-08 by construction, not by hope.                                           |
| AD-13  | One embeddings column of untyped `vector`, with a partial HNSW expression index per index version.                                | architect | Model or dimension changes never mix vectors (AT-39).                                             |
| AD-14  | Import parsing runs in workers. Import commit runs in the API in one transaction.                                                 | architect | Workers never post (Section 6.4 of the PRD). Commit stays atomic (IMP-05).                        |
| AD-15  | `ops.jobs` is the durable work queue. The dispatcher re-publishes stale queued jobs.                                              | architect | Redis loss cannot lose work (REL-07).                                                             |
| AD-16  | restic for encrypted off-site backups with `--keep-daily 7 --keep-weekly 4 --keep-monthly 6`.                                     | architect | Matches the 7/4/6 policy exactly. Encrypts before upload.                                         |
| AD-17  | Sign-in throttling stored in PostgreSQL. Other rate limits in process.                                                            | architect | Security controls do not depend on Redis.                                                         |
| AD-18  | Errors use RFC 9457 problem details with a stable `code` and a correlation ID.                                                    | architect | One error shape for web, mobile, and logs (CON-01).                                               |
| AD-19  | Frontend uses TanStack Router and a client generated by `@hey-api/openapi-ts` (types, fetch client, Zod, Query options).           | architect | Typed URL state (FRE-04) and one source of truth for request shapes.                              |
| AD-20  | ClamAV scans every upload. Scan failure keeps the file quarantined.                                                               | architect | OBJ-05 and SEC-08 require a malware status before activation.                                     |
| AD-21  | UUIDv7 identifiers generated in Python.                                                                                           | architect | Index-friendly. Does not reveal record counts (Section 13.1 of the PRD).                          |
| AD-22  | Backups run in a separate `backup-runner` container with its own queue and role.                                                 | architect | Backup credentials stay out of general workers.                                                   |
| AD-23  | No public sign-up endpoint. The owner account is created with a one-time CLI command.                                             | architect | Removes a whole attack surface for a single-user system.                                          |
| AD-24  | Reports convert flows (income, expense, cash flow, budgets) at the transaction-date rate, and balances and net worth at the as-of-date rate. Every report states its basis. No display amount is stored. | architect | Standard accounting practice. PRD Section 6.3 asks for a stated basis. A display-currency change touches nothing stored (SET-02). |
| AD-25  | A missing exact-date rate uses the nearest earlier rate within 7 days, marked "carried forward". Anything older marks the total incomplete. | architect | No rates are published on weekends and holidays. Never guess beyond a short, visible window (FX-05). |
| AD-26  | In a two-currency transfer or remittance, the actual amounts win. If a reference rate exists for the date, the gap posts to a visible expense line with the system category *FX cost*. A foreign-currency card purchase records the charged amount, and its markup is a report. | architect | Satisfies BR-12 and JRN-09, and shows hidden FX markups on remittances. |
| AD-27  | Nothing posts automatically. Due items appear in the Today view and the cash calendar, and the user records them. Interest and fees post when paid (cash basis). | architect | PRD 6.4 forbids worker posting. BIL-03 matches actual payments to expected items. |
| AD-28  | R1 retrieval indexes user documents and product help. Transactions are reached through structured tools with full-text search. Licensed reference documents come later. | architect | Avoids re-embedding on every posting. No licensed content exists yet. |
| AD-29  | Documents and AI history can be deleted selectively. Financial history is deleted only by erasing the whole instance, including off-site backups. | architect | Keeps the ledger immutable. One user means "delete my data" means everything (DAT-03). |
| AD-30  | A database backup to off-site storage ships in M1. No real data enters the system before that backup passes a restore test. | architect | Real use may start before M3. Losing real financial data is the worst failure. |
| AD-31  | A correction keeps the original financial date. If that date is inside a reconciled period, the user chooses: reopen the reconciliation (audited), or post the correction today. Links move to the new posting in the same transaction. | architect | Past reports stay correct without silently breaking a finished reconciliation. |
| AD-32  | FX uses the Frankfurter v2 feed through MCP `get_rates`. It is blended by default, can be pinned to a provider per currency pair, and records the provider on every rate. | architect | v2 covers AED and INR. Recording the provider satisfies GEO-08. |
| AD-33  | Category, payee, note, tags, country, and external reference are editable labels, and every change is kept in history. Amount, account, date, and currency stay immutable, and changing them is a correction. | owner | Recategorizing and bulk review (DAY-01, DAY-04) stay one click, without filling the ledger with reclassification entries. |
| AD-34  | The CSP keeps no `style-src` and no nonce, so no script may add a `<style>` element. sonner and react-style-singleton (Radix modals) do by default, so `pnpm patch` removes it: sonner's CSS is imported as a stylesheet, and the scroll-lock rules use a constructable stylesheet. `make check-style-injection` guards it ([ADR 0001](adr/0001-sonner-runtime-style-injection.md)). | owner | Keeps SR-24 strict. A patch to maintain costs less than `'unsafe-inline'` or a nonce on a static site. |
| AD-35  | Every credential change increments `identity.owners.version` under the owner row lock. `identity.open_session` takes the version that sign-in read and refuses a stale one with SQLSTATE `KP003`. The step-up write checks the same version. Lock order is the owner row, then the session rows ([ADR 0002](adr/0002-credential-version-guard.md)). | architect | A sign-in or step-up that checked old credentials must not open a session after a change has revoked the others (SEC-05). |
| AD-36  | Secret files are mode `0640` in a `0700` directory. `api` and `migrate` read them through the host group (`group_add: [${KANAKKU_SECRETS_GID}]`). `postgres` copies them as root into a tmpfs. `make up` checks the permissions first ([ADR 0003](adr/0003-secret-file-access-on-native-docker.md)). | architect | Replaces the `0600` rule of the approved ARCHITECTURE 11.5, because Compose ignores `uid`, `gid` and `mode` for file secrets, so a `0600` file is unreadable on a native Docker Engine. |
| AD-37  | Every `kanakku/` image has `pull_policy: never`, and the Compose policy check enforces it. Only `make build` makes these images ([ADR 0004](adr/0004-image-provenance.md)). | architect | A pull from Docker Hub would hand the migrator password and the app key to a namespace that the project does not own. |
| AD-38  | Each job entry point sets and resets the correlation ID per task with a token. A direct caller of a command outside a request runs it in its own context. A test guard fails any test that leaves the correlation ID or the logging state changed ([ADR 0005](adr/0005-correlation-id-context-isolation.md)). | architect | `current_correlation_id()` stores a generated ID in the caller's context. A long-lived caller would otherwise stamp every later audit row with the first ID. |

## 4. System Overview

### 4.1 Runtime topology

```mermaid
flowchart LR
  B["Browser"] -->|HTTPS| C["Caddy (edge)"]
  C -->|"/api/v1/*"| API["api (FastAPI)"]
  C -->|"/api/v1/ai/*"| AI["ai (FastAPI + LangGraph)"]
  API --> PG[("PostgreSQL + pgvector")]
  API --> S3[("SeaweedFS")]
  AI --> PG
  AI --> INF["Inference: LLM, embeddings, OCR"]
  D["dispatcher"] --> PG
  D --> R[("Redis")]
  BT["beat"] --> R
  R --> W["workers: imports, documents, notifications, maintenance"]
  R --> BK["backup-runner"]
  W --> PG
  W --> S3
  W --> AV["ClamAV"]
  W --> INF
  BK --> PG
  BK --> S3
  BK -->|egress| OFF[("Off-site S3")]
  W -->|egress| EXT["Frankfurter MCP, Web Push services"]
  AI -.->|traces| LF["Langfuse stack"]
```

### 4.2 Containers

| **Container**          | **Runs**                                      | **Profile** | **Networks**            | **DB role**          |
|------------------------|-----------------------------------------------|-------------|-------------------------|----------------------|
| caddy                  | Caddy, serves the built web app               | core        | edge, app               | none                 |
| migrate                | Alembic, one-shot before `api` starts         | core        | data                    | `kanakku_migrator`   |
| api                    | `kanakku.entrypoints.api` (uvicorn)           | core        | app, data               | `kanakku_api`        |
| dispatcher             | `kanakku.entrypoints.dispatcher`              | core        | data                    | `kanakku_dispatcher` |
| beat                   | Celery Beat (exactly one)                     | core        | data                    | none (Redis only)    |
| worker-imports         | Celery `-Q imports`                           | core        | data                    | `kanakku_worker`     |
| worker-documents       | Celery `-Q documents`                         | core        | data, inference         | `kanakku_indexer`    |
| worker-notifications   | Celery `-Q notifications`                     | core        | data, egress            | `kanakku_worker`     |
| worker-maintenance     | Celery `-Q maintenance`                       | core        | data, egress            | `kanakku_worker`     |
| backup-runner          | Celery `-Q backup`, `pg_dump`, restic         | core        | data, egress            | `kanakku_backup`     |
| postgres               | PostgreSQL 18+ with pgvector                  | core        | data                    | not applicable       |
| redis                  | Redis (Celery broker only)                    | core        | data                    | not applicable       |
| seaweedfs              | `weed server -s3` (single node)               | core        | data                    | not applicable       |
| clamav                 | clamd and freshclam                           | core        | data, egress            | not applicable       |
| ai                     | `kanakku.entrypoints.ai` (uvicorn)            | ai          | app, data, inference, obs | `kanakku_ai`       |
| llm, embedder, ocr     | Local model servers (exact servers open)      | ai          | inference               | not applicable       |
| langfuse-web, langfuse-worker, clickhouse, langfuse-redis | Self-hosted Langfuse | obs | obs, data          | `langfuse` (own DB)  |
| voice                  | Local realtime voice stack (open decision)    | voice       | app, inference          | not applicable       |

The web app has no runtime server. A multi-stage image builds the React bundle and copies it into the Caddy image.

### 4.3 Networks

| **Network** | **Internal only** | **Purpose**                                                                                 |
|-------------|-------------------|---------------------------------------------------------------------------------------------|
| edge        | no                | Caddy's published port. Bound to `127.0.0.1` in Phase 1 and the VPN address in Phase 2.      |
| app         | yes               | Caddy to `api`, `ai`, `voice`.                                                               |
| data        | yes               | Services to PostgreSQL, Redis, SeaweedFS, ClamAV.                                            |
| inference   | yes               | `ai` and `worker-documents` to model servers. Model servers cannot reach the internet.       |
| obs         | yes               | `ai` to Langfuse.                                                                            |
| egress      | no                | Only for FX fetch, Web Push, ClamAV signature updates, and off-site backup upload.             |

Only Caddy publishes a port. Model weights are downloaded by a setup script (`infra/scripts/fetch-models`), because model servers have no internet access.

### 4.4 Who can do what

| **Process**     | **Can post to ledger** | **Writes**                                                     | **Reads**                                   |
|-----------------|------------------------|----------------------------------------------------------------|---------------------------------------------|
| api             | Yes (the only one)     | Finance schemas through approved functions, `ops`, document metadata | All owner data                         |
| ai              | No                     | `ai` schema only (conversations, runs, drafts, tool results)    | `reporting_ai` views, searchable chunks view |
| worker-*        | No                     | Import staging, document state, notifications, job state        | What the job needs                          |
| worker-documents| No                     | Document state, extractions, chunks, embeddings                 | Document metadata                           |
| dispatcher      | No                     | `ops.outbox_events`, `ops.jobs` dispatch fields                 | Same                                        |
| backup-runner   | No                     | Nothing in the app schemas                                      | Everything (backup only)                    |

Database grants enforce this table (Section 11.4). Code boundaries (Section 6.3) are a second layer.

## 5. Repository Layout

```
kanakkupilla/
├── CLAUDE.md
├── README.md
├── Makefile                  # single entry point: dev, test, lint, build, backup, restore
├── documents/
│   ├── PRD.md
│   ├── ARCHITECTURE.md
│   ├── adr/                  # one file per new architecture decision
│   └── runbooks/             # deploy, restore, move-to-home-server, incidents
├── apps/
│   ├── web/                  # React + TypeScript (Vite)
│   └── mobile/               # Flutter (later)
├── packages/
│   └── api-client/           # generated: TS types, fetch client, Zod schemas, Query options
├── backend/
│   ├── pyproject.toml        # one package; extras per process: api, ai, worker, documents, backup; import-linter contracts in [tool.importlinter] (Section 6.3)
│   ├── uv.lock
│   ├── alembic/              # migrations, run by kanakku_migrator
│   ├── src/kanakku/
│   │   ├── kernel/           # pure shared rules, no I/O
│   │   ├── platform/         # shared infrastructure
│   │   ├── modules/          # one folder per business area
│   │   └── entrypoints/      # api.py ai.py worker.py dispatcher.py beat.py cli.py
│   └── tests/
│       ├── unit/  property/  integration/  contract/  ai_eval/  recovery/
├── infra/
│   ├── compose/              # compose.yaml, compose.dev.yaml, compose.test.yaml, env/*.env.example
│   ├── caddy/                # Caddyfile
│   ├── postgres/             # init: extensions, roles, settings
│   ├── images/               # Dockerfiles: python-base, caddy-web, backup-runner
│   ├── scripts/              # setup-secrets, fetch-models, restore, verify-restore
│   └── secrets/              # git-ignored, created by setup-secrets
└── .github/workflows/        # CI (or equivalent); `make ci` runs the same gates locally
```

Python dependencies use extras so each image installs only what it needs. For example, the `api` image never contains LangChain.

## 6. Backend Structure

### 6.1 Modules

| **Module**      | **Owns**                                                                                  | **Runs in**        |
|-----------------|-------------------------------------------------------------------------------------------|--------------------|
| identity        | Owner account, password, MFA, recovery codes, sessions, preferences, settings              | api                |
| ledger          | Accounts, categories, postings, journal lines, transfers, reversals, reconciliation, balances | api              |
| currency        | Currencies, enabled currencies, rates, overrides, Frankfurter adapter                       | api, maintenance   |
| imports         | Batches, column mapping, staging, validation, duplicates, commit, batch reversal            | api, imports       |
| planning        | Subscriptions, recurring income and bills, budgets, savings goals, cash calendar, planned cash | api             |
| debt            | Loans, loan schedules, remittances                                                         | api                |
| reporting       | Aggregates, net worth, cash flow, Today view, exports, AI read queries                      | api, ai            |
| documents       | Uploads, lifecycle, extraction routing, OCR, chunking, embedding, retrieval                 | api, documents, ai |
| notifications   | In-app notices, digests, quiet hours, Web Push                                              | api, notifications |
| audit           | Audit search and export (writing is in `platform/audit`)                                    | api                |
| drafts          | Confirmation of AI drafts into real commands                                               | api                |
| assistant       | LangGraph graphs, tools, model gateway, provider registry, evaluation hooks                 | ai only            |

### 6.2 Module anatomy

Every module uses the same layout. A builder who knows one module knows all of them.

```
modules/ledger/
  public/
    commands.py   # write use cases other modules may call
    queries.py    # read use cases other modules may call
    schemas.py    # Pydantic command, request, and response types
  domain/         # pure rules: posting builder, sign rules, reversal builder (imports kernel only)
  commands.py     # write use cases; each opens exactly one unit of work
  queries.py      # read use cases
  repository.py   # SQL only; no business rules
  models.py       # SQLAlchemy tables in schema "ledger"
  router.py       # FastAPI routes; parse, call, map. No logic.
  tasks.py        # Celery handlers for this module's jobs (if any)
  errors.py       # module error codes
```

The rules for each layer are:

- `router.py` calls commands or queries only.
- `commands.py` builds results with `domain/`, then persists them with `repository.py` inside one unit of work.
- `domain/` has no I/O. It imports nothing from SQLAlchemy, FastAPI, httpx, or Celery.
- Business formulas live in `domain/` or `kernel/` once (MNT-02). Routers, tasks, and the UI never repeat them.

### 6.3 Import boundaries (import-linter, enforced in CI)

1. `kernel` imports no other `kanakku` package and no I/O library.
2. `platform` imports `kernel` only.
3. A module imports another module only through `<module>.public`.
4. Inside a module, layers point downward: `router` → `commands | queries | tasks` → `domain | repository` → `models`.
5. `assistant` must not import any `*.public.commands`. It may import `*.public.schemas`, `reporting.public.queries`, and `documents.public.queries`.
6. `*.tasks` must not import `ledger.public.commands` or any command that posts.
7. No module except `assistant` imports `langchain`, `langgraph`, or `langfuse` (LC-01).

The contracts live in `[tool.importlinter]` of `backend/pyproject.toml`. There is no separate `.importlinter` file. Since M0 there are five: `kernel-is-pure` (rule 1), `platform-imports-no-module` (rule 2, in the form "`platform` imports no module and no entrypoint"), `identity-layers` (rule 4), `domain-has-no-io` (Section 6.2), and `sr18-outbound-http` (SR-18). Rule 3 has no contract. `backend/tests/architecture/test_boundaries.py` checks it, because import-linter cannot say "only through `<module>.public`" for every module. Rules 5 to 7 arrive with the modules they guard. grimp reduces an external import to its top-level package, so a contract cannot forbid `urllib.request` or `http.client` without also forbidding `urllib.parse`. `backend/tests/architecture/test_outbound_http.py` scans for those two modules and for `aiohttp` (SR-18).

### 6.4 Shared code catalogue (one implementation each)

| **Concern**                  | **Location**                    | **Used by**                                  |
|------------------------------|---------------------------------|----------------------------------------------|
| Money type, minor units, rounding | `kernel/money.py`          | All money paths                              |
| FX conversion with evidence  | `kernel/fx.py`                  | ledger, reporting, debt, planning            |
| Recurrence and due dates     | `kernel/recurrence.py`          | planning, debt, notifications, schedules     |
| IDs (UUIDv7), clock, time zones | `kernel/ids.py`, `kernel/clock.py` | All                                     |
| Error types and codes        | `kernel/errors.py`              | All                                          |
| Strict types (`DecimalString`, `CurrencyCode`, `CountryCode`, `Cursor`) | `kernel/types.py` | All schemas         |
| Redaction rules              | `kernel/redaction.py`           | Logging, Langfuse, error reports             |
| Settings and secrets         | `platform/config.py`            | All entrypoints                              |
| Unit of work (transaction + owner context + timeouts) | `platform/db/`   | All repositories                         |
| Idempotency store            | `platform/idempotency/`         | Posting, import commit, export, draft confirm |
| Outbox events and durable jobs | `platform/outbox/`, `platform/jobs/` | Commands, dispatcher, workers          |
| Schedules and occurrences    | `platform/schedules/`           | planning, notifications, maintenance         |
| Outbound HTTP (timeouts, retries, circuit breaker, host allowlist) | `platform/http/` | FX, push, inference, ClamAV |
| Object storage client        | `platform/storage/`             | documents, imports, exports, backup          |
| Session validation, CSRF, Origin, rate limits | `platform/security/` (session, CSRF) and `platform/web/gate.py` (the gate) | api, ai |
| App factory, error handlers, pagination, ETag | `platform/web/`        | api, ai                                      |
| Audit writer                 | `platform/audit/`               | All commands                                 |
| Logging, metrics, correlation IDs | `platform/telemetry/`      | All                                          |

### 6.5 Entrypoints

| **Entrypoint**   | **Starts**                                                                 |
|------------------|----------------------------------------------------------------------------|
| `api.py`         | FastAPI app with all module routers except `assistant`.                     |
| `ai.py`          | FastAPI app with `assistant` routes, SSE, and LangGraph runtime.            |
| `worker.py`      | Celery app. The queue comes from the command line.                          |
| `dispatcher.py`  | Outbox fan-out and job publishing loop.                                    |
| `beat.py`        | Celery Beat with one schedule: `scan_schedules` every 60 seconds.            |
| `cli.py`         | `create-owner`, `revoke-sessions`, `approve-provider`, `reindex`, `maintenance on/off`, `verify-ledger`. M0 builds `create-owner`, `revoke-sessions` and `maintenance`. The CLI runs as `kanakku_migrator` through the `migrate` service (`make create-owner`, `make maintenance-on`). |

## 7. Data Architecture

### 7.1 PostgreSQL layout

One database, `kanakku`, with one schema per module: `identity`, `ledger`, `currency`, `imports`, `planning`, `debt`, `reporting`, `reporting_ai`, `documents`, `ai`, `notify`, `audit`, and `ops`. Langfuse uses a separate database, `langfuse`, in the same cluster with its own role (CMP-05).

### 7.2 Common columns and conventions

| **Rule**                     | **Implementation**                                                                                      |
|------------------------------|---------------------------------------------------------------------------------------------------------|
| Identifiers                  | `uuid` primary keys, UUIDv7, generated in Python. They expose creation time only.                        |
| Ownership                    | `owner_id uuid not null` on every owned table, with RLS (Section 7.8).                                   |
| Editable records             | `version int not null` for If-Match concurrency (CON-05).                                               |
| Event time                   | `timestamptz` in UTC.                                                                                   |
| Financial date               | `financial_date date` plus `time_zone text` (IANA) on postings and their lines (BR-07).                   |
| Codes                        | `char(3)` ISO 4217 currency and `char(2)` ISO 3166 country, checked against reference tables.             |
| Deletes                      | Foreign keys state `ON DELETE` behaviour explicitly. Posted ledger rows are never deleted.                 |

### 7.3 Money and FX

- **Storage.** Amounts use `numeric(20,4)`, which covers every ISO 4217 minor-unit size. Rates use `numeric(30,12)`. A trigger checks that each amount has no more decimals than its currency allows.
- **Python.** `decimal.Decimal` with a 38-digit context. `kernel/money.Money` allows arithmetic only between equal currencies.
- **Rounding.** Converted values are rounded to the currency's minor unit with `ROUND_HALF_EVEN` at the posting boundary only (FX-07). Any difference becomes a visible residual line (BR-12).
- **JSON.** Money travels as decimal strings. `kernel/types.DecimalString` rejects JSON numbers on input (BR-08, CON-02).
- **Rate convention.** Display-currency units per one unit of source currency (BR-03).
- **FX evidence.** `currency.fx_evidence` rows hold rate, base, quote, effective date, source (`frankfurter` or `manual`), retrieval time, and for manual rates the author and reason. Journal lines reference evidence rows. Reversals reuse them (BR-11).
- **Report conversion (AD-24, AD-25).**
  - Flows (income, expense, cash flow, budgets) convert each line at the rate for its financial date.
  - Balances and net worth convert at the rate for the as-of date.
  - Each report returns its basis, rate dates, and any carried-forward or missing rates (DSH-06).
  - Nothing converted is stored on journal lines, so a display-currency change rewrites nothing.

### 7.4 Ledger

**Tables.**

- `ledger.accounts`: name, type, nature (`asset`, `liability`, `income`, `expense`, `equity`, `clearing`), currency (null for multi-currency nominal accounts), status, country, `version`.
- Nominal accounts:
  - one `income` and one `expense` account, both multi-currency;
  - `equity:opening-balances` (JRN-06);
  - `equity:rounding`;
  - `clearing:remittance-in-transit`.
  
  Categories are labels, not accounts (AD-33).
- `ledger.categories`: name, kind (`income` or `expense`), parent, `system` flag, archived. The system categories are *Fees*, *Interest*, and *FX cost*.
- `ledger.postings`: `kind`, `financial_date`, `time_zone`, `ledger_currency`, `source` (`manual`, `import`, `ai_draft`, `due_item`), `source_ref`, `reverses_posting_id` (unique), `corrects_posting_id`, `refund_of_posting_id`, `created_at`, `created_by`. **Immutable.**
- `ledger.journal_lines`: account, account-currency debit and credit, ledger-currency debit and credit, original amount and currency, `fx_evidence_id`, `line_kind` (`normal`, `fee`, `interest`, `fx_difference`, `rounding`), `financial_date`. **Immutable.**
  - Each amount is non-negative.
  - Exactly one side is non-zero.
  - The account side and the ledger side match.
- `ledger.posting_details`: the editable data of a posting. Payee, note, tags, country, external reference, clearing and reconciliation status, and `version`.
- `ledger.line_categories`: one editable category per income or expense line, with `version`. Each split line has its own category (TXN-04).
- `ledger.label_history`: append-only. Each label change records the field, old value, new value, actor, time, and source (`manual`, `bulk`, `rule`, `accepted_suggestion`).

**Ledger currency per posting (architect).**

- If all lines share one currency, that currency is the ledger currency. Same-currency entry then needs no rate (GEO-05).
- In a cross-currency posting, the ledger currency is the currency of the funding side. The other side's ledger value comes from the actual amounts both sides record, and the implied rate becomes FX evidence.

**Cross-currency differences and residuals (AD-26).**

- The actual amounts on both legs always win.
- If a reference rate exists for the financial date (from Frankfurter, or a reference rate the user enters):
  - value the receiving leg at that rate in the ledger currency;
  - post the gap to `expense` with `line_kind = fx_difference` and the system category *FX cost*;
  - store the effective rate and the reference rate as FX evidence.
- If no reference rate exists, the implied rate is the evidence and there is no difference line.
- When per-line conversion leaves a sub-unit remainder, a `rounding` line on `equity:rounding` absorbs it (BR-12, JRN-09).
- Example: a remittance sends AED 1,000 and INR 22,500 arrives. At a reference rate of 22.60, the INR leg is worth AED 995.58, so AED 4.42 posts as *FX cost*.

**Write path (AD-10).**

- Runtime roles have no `INSERT`, `UPDATE`, or `DELETE` on `postings` or `journal_lines`.
- The API calls `ledger.post(posting jsonb, lines jsonb)` or `ledger.post_many(...)`. These are `SECURITY DEFINER` functions owned by the migrator role, with a fixed `search_path`. They insert a new posting and its lines atomically, so lines can never be added to an old posting.
- A `DEFERRABLE INITIALLY DEFERRED` constraint trigger checks at commit that ledger debits equal ledger credits and that the posting has at least two lines (JRN-05).

**Ledger treatment of PRD Section 6.2 (Dr = debit, Cr = credit):**

| **Event**                 | **Lines**                                                                                       |
|---------------------------|-------------------------------------------------------------------------------------------------|
| Expense                   | Dr `expense` (category label) / Cr cash, bank, or card                                            |
| Income                    | Dr bank / Cr `income` (category label)                                                           |
| Transfer, same currency   | Dr target / Cr source. Fee: Dr `expense` (*Fees*) / Cr source                                     |
| Transfer, cross-currency  | Dr target (target currency) / Cr source (source currency). Ledger currency = source currency. Gap against a reference rate: Dr `expense` (*FX cost*) |
| Card charge, card payment | Charge: Dr `expense` (category label) / Cr card. Payment: Dr card / Cr bank                       |
| Loan disbursement         | Dr bank / Cr loan                                                                               |
| Loan payment              | Dr loan (principal) + Dr `expense` (*Interest*) + Dr `expense` (*Fees*) / Cr bank                 |
| Linked refund             | Dr bank / Cr `expense` with the original line's category. `refund_of_posting_id` is set           |
| Remittance sent           | Dr `clearing:remittance-in-transit` / Cr source. Fees: Dr `expense` (*Fees*) / Cr source          |
| Remittance received       | Dr destination / Cr `clearing:remittance-in-transit`. Gap against a reference rate: Dr `expense` (*FX cost*) |
| Savings contribution      | Transfer. The goal link lives in `planning` and never changes ledger meaning                     |

**Balances (AD-11).**

- An account balance is the sum of its journal lines up to a date, read through a covering index on `(account_id, financial_date, id)`.
- Net worth history reads `reporting.balance_snapshots`: per account, per month-end, rebuilt nightly, and convertible with dated rates.
- A nightly job rebuilds a sample of balances and compares them (JRN-10).

**Labels (AD-33).**

- **Locked:** line amounts, accounts, financial date, and currencies. Changing any of them is a correction (AD-31).
- **Editable:** category, payee, note, tags, country, and external reference.
  - `ledger.public.commands.relabel` takes `If-Match` and writes `label_history` and an audit event in the same transaction.
- **Fixed categories:** lines with `line_kind` of `fee`, `interest`, `fx_difference`, or `rounding` have fixed system categories and cannot be relabelled. They carry financial meaning.
- **Bulk review (DAY-04):** checks each selected row's version on its own and returns a result per row.
- **Category rules (DAY-05) and suggestions:**
  - Rules live in `ledger.category_rules`, with mode `suggest` or `auto`.
  - Rule and AI suggestions go to `ledger.category_suggestions` and change nothing until the user accepts them (DAY-06).
  - Only a user-created `auto` rule sets a category without review, and only on new entries.
- **Reports:** reports group by the current label. Relabelling changes past category totals. Balances, net worth, and net cash flow never change.
- **Corrections:** a correction copies the labels to the replacement posting unless the correction changes them.

**Due items post only when recorded (AD-27).**

- Expected salary, bills, subscriptions, and loan installments live in `planning` and `debt` as due items. They never touch the ledger on their own.
- The Today view and the cash calendar list them. **Record** opens a prefilled form, and the normal posting command runs with `source = due_item`.
- **Match** links an existing posting instead (BIL-03).
- Loan interest and fees post when paid (cash basis). Planned schedules stay plans (LON-03).

**Corrections (AD-31).**

- A correction is one command. It reverses the original and posts the replacement, which sets `corrects_posting_id`.
- By default the correction keeps the original financial date.
- If the account is reconciled through that date, the command fails with `Conflict` (`reconciled_period`). The UI then offers two choices:
  - reopen the reconciliation (audited), or
  - post the correction on today's date.
- In the same transaction, the command moves links from the original posting to the replacement: receipts, subscription and goal links, remittance links, and the import row.

### 7.5 Operations tables (`ops` schema)

**`ops.idempotency_keys`**

- Primary key `(owner_id, operation, key)`. Also stores `request_hash` (SHA-256 of the RFC 8785 canonical JSON of the request), `response_status`, `response_body`, and `expires_at`.
- The command inserts the key in the same transaction as its effect.
- A concurrent duplicate waits on the unique index, then finds the committed row:
  - Same hash: return the stored response.
  - Different hash: `422 idempotency_key_reused` (CON-03).

**`ops.outbox_events`**

- Facts written in the command transaction, such as `ledger.posting_created v1`. The payload holds IDs and versions only (JOB-02).
- The dispatcher fans each event out to its subscriber job kinds, using a static map in code. Each job gets `dedupe_key = event_id + job_kind`.

**`ops.jobs`** (AD-15)

- Columns: `kind`, `queue`, `dedupe_key` (unique), `payload` (IDs only), `status` (`queued`, `running`, `succeeded`, `failed`, `uncertain`, `cancelled`), `attempts`, `max_attempts`, `available_at`, `dispatched_at`, `lease_owner`, `lease_until`, `last_error_code`, `correlation_id`, `result`.
- Commands that need specific work insert the job directly in their transaction.

**Dispatcher loop.**

1. Wake on `LISTEN ops_new` (sent by an insert trigger at commit) or every 5 seconds.
2. Claim events and runnable jobs with `FOR UPDATE SKIP LOCKED`.
3. Fan out events. Publish runnable jobs to Celery with `task_id = job_id`. Set `dispatched_at`.
4. Re-publish `queued` jobs whose `dispatched_at` is older than the redispatch window. This recovers jobs lost when Redis loses messages.

**Worker protocol (in `platform/jobs`, JOB-05).**

1. Claim the job: `UPDATE ... SET status='running', lease_until=... WHERE id=$1 AND (status='queued' OR lease_until < now()) RETURNING *`.
2. If no row comes back, the message is a duplicate. Acknowledge it and stop.
3. Run the handler with the job's owner as the RLS context, and with the job's `correlation_id` as the correlation ID. The wrapper sets the ID with a token at the start of each task and resets it at the end (AD-38).
4. In one transaction, save the durable result and set `succeeded`.
5. Acknowledge the message.

Failures are classified as retryable (back off and requeue), permanent (`failed`, plus a notice), or uncertain (`uncertain`, plus a review item in the Today view) (JOB-06).

**Celery settings.** `acks_late=True`, `task_reject_on_worker_lost=True`, `worker_prefetch_multiplier=1`, soft and hard time limits per queue, broker `visibility_timeout` greater than the longest hard limit, and `task_ignore_result=True`. Results live in PostgreSQL.

**Schedules.**

- `ops.schedules` holds the rule as structured fields, the time zone, and `next_occurrence_at`.
- `ops.occurrences` has a unique constraint on `(schedule_id, planned_for)` (JOB-10).
- Beat sends `scan_schedules` every minute. The scan locks due schedules with `SKIP LOCKED`, inserts every missed occurrence once (`ON CONFLICT DO NOTHING`), creates one job per occurrence, and advances `next_occurrence_at` (JOB-11).
- Reminders for occurrences missed while the laptop slept are grouped into one "while you were away" digest rather than sent one by one.

**Recurrence (`kernel/recurrence.py`).**

- Frequency, interval, anchor day, and an explicit month-end policy (`clamp_to_last_day`).
- Local dates convert to instants with `zoneinfo`. A non-existent local time moves forward to the first valid instant.
- Property tests cover short months, leap days, and DST changes (SUB-03).

**Other `ops` tables.**

- `ops.provider_registry`: provider, purpose, data class, endpoint, region, retention, training terms, approved fallback, approver, and time (PRV-01).
- `ops.maintenance`: a single row that holds the maintenance flag.
- `ops.deletion_manifest`: IDs and checksums of deleted content, kept until every backup that holds them has expired (RCV-12).

### 7.6 Documents, chunks, and embeddings

**Tables.**

- `documents.documents`: kind (`receipt`, `statement`, `agreement`, `note`, `import_file`) and current version.
- `documents.versions`:
  - `original_filename` (metadata only), declared and detected media type, size, SHA-256, and server-generated `object_key` (OBJ-01, OBJ-02)
  - `storage_state`, `malware_status`, `index_state` (OBJ-03, OBJ-04)
  - language
- `documents.extractions` and `documents.extracted_fields`: method, OCR model version, page, region, value, and confidence. Extracted fields are draft values only (REC-02, REC-08).
- `documents.index_versions`: embedding model, dimensions, chunker version, and status (`building`, `validating`, `active`, `retired`).
- `documents.chunks`: owner, document version, index version, ordinal, text, `fts_config regconfig`, `tsv` generated from `to_tsvector(fts_config, text)`, page, region, checksum, language, `embedding vector` (no fixed dimension), and embedding model version (HYR-04).

**Indexes (AD-13).**

- A GIN index on `tsv`.
- One partial HNSW expression index per index version, for example `USING hnsw ((embedding::vector(1024)) vector_cosine_ops) WHERE index_version_id = '<id>'`.
- The indexer creates each partial index through a `SECURITY DEFINER` function that accepts only a UUID and an integer dimension.
- Use `halfvec` instead of `vector` if evaluation shows no recall loss. It halves memory.

**Visibility.**

- The view `documents.searchable_chunks` (`security_barrier`) exposes only chunks whose index version is `active`, whose document version is `active` and current, and whose `index_state` is `ready` (OBJ-07, HYR-05).
- The `ai` role reads only this view.

**Reindexing (OBJ-08, HYR-06).**

1. Create a new index version in `building`.
2. Chunk and embed every active document into it.
3. Validate it with the evaluation set.
4. In one transaction, mark it `active` and retire the old one.
5. Drop the old partial index later.

### 7.7 AI tables (`ai` schema)

- `ai.conversations` and `ai.messages`. Messages store their Langfuse trace ID for feedback (LF-05).
- `ai.runs`: graph name, graph version, LangGraph `thread_id`, status, current draft, retention date.
- `ai.run_events`: milestone events per run with a sequence number, used to resume SSE (CON-09).
- `ai.drafts`: kind, status (`open`, `awaiting_confirmation`, `confirmed`, `cancelled`, `expired`, `superseded`), current version, expiry, and `posting_ref`.
  - The `api` role may update only `status`, `confirmed_version`, `posting_ref`, and `confirmed_at`, through column-level grants.
- `ai.draft_versions`: immutable. Each holds the payload, validated against the target command schema, plus source input reference and missing fields (AIV-06).
- `ai.tool_results`: tool name, arguments, filters, FX basis, as-of time, and result. Every number in an answer points here (HYR-09).
- `ai.citations` and `ai.feedback`.
- LangGraph checkpoint tables are created by `langgraph-checkpoint-postgres` in a migration and linked by `thread_id`. Deleting a run deletes its checkpoints (LGR-08).

### 7.8 Row-level security (AD-02)

- Every owned table has `ENABLE` and `FORCE ROW LEVEL SECURITY`, with one policy, `owner_isolation`: `USING (owner_id = NULLIF(current_setting('app.owner_id', true), '')::uuid)` and the same expression as `WITH CHECK`. For `identity.owners` the column is `id`. Only `owner_rls_statements` and `apply_owner_rls` in `backend/src/kanakku/platform/db/migration_helpers.py` write this SQL, and every migration that creates an owned table calls them.
- If the setting is missing or empty, no rows match, and no row can be inserted. The policy fails closed. `NULLIF` is there because a pooled connection keeps `app.owner_id` as an empty string after the transaction that set it. Without `NULLIF`, the cast `''::uuid` would raise `invalid input syntax for type uuid` instead of matching nothing. With it, the predicate becomes `owner_id = NULL`, which is never true. A unit of work with no principal sets the empty string (`platform/db/uow.py`), never a stand-in owner.
- Tables that hold no owner data have no `owner_id` and no policy. They are listed in `NON_OWNED_TABLES` (same file), and a guard test fails if a listed table has an `owner_id` column. M0 lists two: `ops.maintenance` and `identity.signin_attempts`. The sign-in log has no owner because it records attempts before any owner is known, and no runtime role has a grant on it: only the identity definer functions read and write it.
- One exception: product-help chunks (AD-28) have `owner_id IS NULL` and `visibility = 'system'`. The `documents.chunks` policy also allows those rows. They contain no private data.
- The unit of work runs `SET LOCAL app.owner_id` from a `Principal` object. Only two code paths can create a `Principal`:
  - session validation, for requests
  - `Principal.for_job(job_row)`, for workers
  
  Code never builds one from request input, model input, or tool arguments (PRV-04).
- Only `kanakku_migrator` and `kanakku_backup` have `BYPASSRLS`. Migrations and `pg_dump` need it.
- **Views and definer functions do not inherit this protection.** `FORCE` does not help here, because PostgreSQL tests `BYPASSRLS` before `FORCE`.
  - A plain view reads its tables with the rights of the view owner. The migrator owns every object that a migration creates, and it has `BYPASSRLS`. So a migrator-owned view returns the rows of every owner. A materialised view has no RLS at all and stores the rows of every owner.
  - A `SECURITY DEFINER` function owned by the migrator runs with RLS off, so `WITH CHECK` never fires inside it. Each function (`ledger.post*`, and the identity sign-in functions of M0) decides owner scope itself. It raises `42501` on an owner mismatch (an owner argument differs from `app.owner_id`) or on a missing scoped owner, or it returns only the scoped owner's rows. In M0, `signin_recovery_codes` and `open_session` raise `42501` on an owner mismatch. `record_signin_failure` has no owner argument. It raises `42501` when the scoped owner does not exist. `signin_lookup` and `resolve_session` return no row for another owner. `signin_throttle_state` reads no owner data, so it has no check. This is part of "validates every argument" in SR-08. The tests of each function must show that a scope for another owner gets the error or no row.
  - M0 has no view. The guard `find_unreviewed_views` (`backend/tests/integration/db/guards.py`) fails on any view or materialised view in a module schema that is not in `ALLOWED_VIEWS`. Before the first view ships (`documents.searchable_chunks` in M4, `reporting_ai` in M4), an ADR must settle three things: the view owner (for example a `NOLOGIN` role without `BYPASSRLS` that holds `SELECT` on the base tables), `security_invoker`, and an explicit owner predicate in the view. Until that ADR exists, do not assume that a `reporting_ai` view is safe to grant to `kanakku_ai`.

### 7.9 Migrations

- Alembic in `backend/alembic`, run by the one-shot `migrate` container with `kanakku_migrator` before `api` and `ai` start (CMP-06).
- Migrations are forward-only after release. Breaking changes use expand-and-contract.
- Role grants, RLS policies, `SECURITY DEFINER` functions, and triggers live in migrations, so a clean host is reproducible.

### 7.10 Room for growth

- No partitioning now. `financial_date` on journal lines keeps yearly partitioning possible later.
- `reporting` reads through query functions, so a future materialized view or snapshot table changes one module.
- Vector access stays inside `documents` repositories, so a dedicated vector store is a module-local change (Section 8.5 of the PRD).

### 7.11 Data deletion (AD-29)

| **What**                     | **How**                                                                                                                    |
|------------------------------|----------------------------------------------------------------------------------------------------------------------------|
| A document                   | Deletion order in Section 8.6. Past citations show "unavailable" (AT-24).                                                  |
| AI history                   | Deleting a conversation removes its messages, runs, checkpoints, tool results, and drafts (AI-07, LGR-08). Retention jobs do the same on expiry (RET-03). |
| An account                   | Archive it (LED-07). Its history stays in reports. Posted records are not deleted one by one.                             |
| Everything (DAT-03)          | `cli.py erase-instance` with step-up authentication. It stops the stack, deletes all volumes, deletes the off-site restic repository, and prints what was removed. The confirmation text states the backup consequences (RET-07, RCV-15). |

## 8. Key Flows

### 8.1 Manual posting

1. The browser sends `POST /api/v1/transactions` with an `Idempotency-Key` header, the CSRF header, and decimal strings.
2. Caddy applies the size limit. Middleware assigns a correlation ID, resolves the session to a `Principal`, checks CSRF and Origin, and applies rate limits.
3. The router validates the body and calls `ledger.public.commands.record_transaction`.
4. The domain builds the lines: account sign rules (LED-01), splits that sum exactly (TXN-04), FX conversion with evidence, and residual lines.
5. In one unit of work:
   1. Claim the idempotency key.
   2. Call `ledger.post()` and write the posting state row.
   3. Write the audit event and the outbox event `ledger.posting_created`.
   4. Store the response on the idempotency key.
   5. Commit. The balance trigger runs at commit.
6. The API returns `201` with an ETag. The client invalidates its Query keys. There are no optimistic updates (FRE-07).
7. On a timeout, the client retries with the same key and receives the original result (CON-07).

### 8.2 Reversal and correction

- `POST /api/v1/postings/{id}/reverse` mirrors the original lines, reusing the stored account values, ledger values, and FX evidence (BR-11).
- The unique `reverses_posting_id` blocks a second reversal of the same posting.
- A correction is a reversal plus a new posting in one transaction (LED-04). Dating, reconciled periods, and link moves follow AD-31 (Section 7.4).

### 8.3 AI capture to confirmed posting

1. The browser sends `POST /api/v1/ai/runs {graph: "capture", input}`, then opens `GET /api/v1/ai/runs/{id}/events` (SSE).
2. The graph extracts a draft whose payload type is the target command schema from `*.public.schemas`. It interrupts to ask for each missing required field (CAP-03). Each answer creates a new draft version.
3. The graph runs a duplicate check through reporting queries and adds any warning to the preview (CAP-07).
4. At the preview interrupt, the draft becomes `awaiting_confirmation` at version *n*. The browser shows exactly version *n*. Any edit creates version *n+1* and needs a new review (AIV-06).
5. The user clicks **Confirm**. The browser sends `POST /api/v1/drafts/{id}/confirm {version: n}` with an idempotency key fixed for that draft version.
6. The API `drafts` module:
   1. Locks the draft row.
   2. Checks status, current version, and expiry.
   3. Validates the payload again.
   4. Calls **the same command the manual flow uses** (CAP-08).
   5. Marks the draft `confirmed`.
   6. Writes an audit event with the draft version (AIV-09).
   7. Commits.
7. The browser sends `POST /api/v1/ai/runs/{id}/resume`. The AI service reads the draft status from the database and never trusts the request body. The graph then moves to its result state (LGR-03).
8. Closing the preview, cancelling, or letting the draft expire creates no posting (AT-18).

Voice uses the same graph. The voice stack sends only finalized transcript events (VOI-03).

### 8.4 AI question (RAG)

1. The browser sends `POST /api/v1/ai/runs {graph: "ask", question}` and opens the SSE stream.
2. The graph classifies the request and picks tools from that graph's allowlist (RAG-03).
3. Tools call `reporting.public.queries` under the `ai` role, against `reporting_ai` views, with a statement timeout. Each result is stored in `ai.tool_results`.
4. If documents are needed, the graph runs hybrid retrieval (Section 9.5). Retrieved text is wrapped as quoted data with source IDs (RAG-05).
5. The model writes the answer as structured output. Numbers appear only as slots such as `{{tool:<id>.total}}`, and citations appear as `[[chunk:<id>]]` (AD-12).
6. The verifier checks four things:
   - Every slot resolves to a stored tool result.
   - Every citation is in the retrieved set and is still searchable (HYR-10).
   - No bare numeric amounts appear outside slots.
   - Facts, calculations, and estimates are labelled (RAG-09).
   
   On failure, the graph regenerates once. It then returns "not enough evidence" (AI-05).
7. The server fills the slots with exact decimal strings and stores the message and citations. Streamed deltas show slots as placeholders, and the final validated message replaces the streamed text.

### 8.5 File import (CSV, XLSX)

1. The browser sends `POST /api/v1/imports` (multipart).
   - The API streams the file to `quarantine/{document_id}/{version_id}`, computing SHA-256 on the way and enforcing 50 MB or 100,000 rows (OBJ-06).
   - It writes the version as `quarantined`, creates the job `documents.validate`, and returns `202`.
2. The validation job checks the file signature against the type, the limits, and ClamAV. On success, the file becomes `active` and the job `imports.detect_columns` runs.
3. The user maps columns. Mappings can be saved as reusable templates. The job `imports.parse` then parses in a sandbox subprocess (Section 11.6) and writes `imports.staged_rows` with raw values, row checksum, parsed values, and errors with row numbers (IMP-03). Duplicate candidates are flagged (IMP-04).
4. The user reviews each row: accept, skip, or fix.
5. The browser sends `POST /api/v1/imports/{batch}/commit` with an idempotency key. The API commits in **one transaction** using the same ledger domain builder and `ledger.post_many()`. It links each staged row to its posting (IMP-05, AD-14). The commit route has a longer statement timeout of 120 seconds.
6. Batch reversal posts a reversal for every posting in the batch, in one command (IMP-06).

### 8.6 Document upload, OCR, and indexing

1. Upload and validation work as in Section 8.5, steps 1 and 2.
2. The job `documents.extract` routes by detected type (REC-06):

   | **Type**  | **Route**                                                                                       |
   |-----------|-------------------------------------------------------------------------------------------------|
   | TXT       | Decode as UTF-8.                                                                                |
   | PDF       | Extract text with pypdfium2. If the text is empty or too short, rasterize the pages and OCR them. |
   | JPEG, PNG | OCR.                                                                                            |
   | SVG       | Rasterize with `resvg` in a sandbox with no network and no external references, then OCR.        |

   OCR calls the PaddleOCR-VL server over the `inference` network.
3. The job writes extraction rows and draft field values, recording page, region, and model version (REC-08).
4. The job `documents.index` chunks the text, embeds it in batches, and inserts chunks under the active index version. It then sets `index_state = ready`.
5. If OCR or embedding is down, `index_state` becomes `pending` or `failed` with retry. The original stays downloadable, and no draft posts (REC-04, AT-23).

**Deletion order (OBJ-10).**

1. Exclude the source from retrieval (`delete_pending`).
2. Delete its chunks and embeddings.
3. Add it to the deletion manifest.
4. Delete the object idempotently. An object that is already missing counts as success (AT-35).

### 8.7 FX rates

- A daily maintenance job fetches rates for enabled currency pairs through the Frankfurter MCP `get_rates` tool (GEO-08, AD-32). The adapter uses the Python MCP client behind `platform/http` limits.
  - The v2 feed blends many central-bank providers by default. Optional per-pair settings pin a `provider` or dataset key.
  - Each stored rate records the provider or `blended`.
  - Use only ISO 4217 currency codes. Frankfurter also returns other assets, and the adapter rejects them (GEO-10).
- The daily job also backfills rates for any financial date that a posting uses but that has no rate yet. Reports then use exact dates (AD-24).
- An on-demand job fetches the rate for a historical date when the user asks for a reference rate.
- Responses are validated, then stored as FX evidence. Conversion always runs in `kernel/fx.py` (IT-25).
- Manual rates are always available and record author and reason (FX-03, BR-06).
- A rate older than the configured freshness limit marks dependent totals as incomplete (FX-05).

### 8.8 Notifications and Web Push

- Events become notification jobs. The `notifications` module writes an in-app notice that holds an event class and an opaque reference only.
- If push is enabled and quiet hours do not apply, the module sends Web Push with VAPID through `pywebpush`.
- Push endpoints must match an allowlist of known push-service hosts, which prevents SSRF from a malicious subscription URL.
- A `404` or `410` response revokes that subscription (NOT-10).
- Security notices ignore routine preferences (NOT-04).
- In-app live updates use `GET /api/v1/events` (SSE). Events only invalidate queries (FRE-10).

### 8.9 Logout

1. `POST /api/v1/auth/sign-out` revokes the session row, audits `auth.signout`, and clears the cookie (`Max-Age=0`). It is the one unsafe route that still works in maintenance mode.
2. Every SSE stream re-checks its session on each heartbeat (15 seconds) and closes when the session is revoked.
3. The client:
   - closes EventSource and WebRTC
   - calls `queryClient.clear()`
   - resets the Zustand stores
   - tells other tabs through `BroadcastChannel`
   
   This covers FRE-11 and AT-32.

## 9. AI Service

### 9.1 Process and endpoints

- The service is a separate FastAPI process (`entrypoints/ai.py`), async for streaming. It calls the shared synchronous query functions in worker threads (AD-08).
- Caddy routes `/api/v1/ai/*` to it. It validates the session cookie and CSRF with the same `platform/security` code as the API.
- Endpoints:
  - runs: create, events (SSE with `Last-Event-ID`), input, resume, cancel
  - drafts: read, edit (creates a version)
  - conversations: list, delete
  - feedback

### 9.2 Graphs (LangGraph)

| **Graph** | **Nodes**                                                                                                   |
|-----------|-------------------------------------------------------------------------------------------------------------|
| `ask`     | classify → plan → tools and retrieve → compose → verify → respond                                           |
| `capture` | extract → validate → ask_missing (interrupt) → duplicate_check → preview (interrupt) → await_confirmation (interrupt) → result |
| `setup`   | display currency (interrupt, no default, GEO-03) → time zone → first account (draft) → first import or transaction |

- Checkpoints use the PostgreSQL checkpointer.
- Each run stores its graph version. On deploy, runs on an older graph version are cancelled safely. Their drafts stay readable but need a new preview.
- Only `await_confirmation` can lead to a submitted result, and only through Section 8.3, step 7 (AIV-01).

### 9.3 Model gateway and provider registry

`assistant/gateway/` is the only path to any model:

- **Registry check.** The (provider, purpose, data class) combination must be approved in `ops.provider_registry`, or the call fails closed (PRV-01, PRV-13). Approval uses `cli.py approve-provider`, which writes an audit event.
- **Clients.** The OpenAI-compatible chat and embedding API through `langchain-openai` with a local `base_url`, plus an OCR HTTP client. Changing servers or hosts is configuration (AD-05).
- **Limits.**
  - Timeouts and maximum tokens.
  - A per-run budget for retrieval count, tokens, and time (RAG-07).
  - A concurrency semaphore sized for the local hardware.
- **Fallbacks.** Only fallbacks that are registered and approved are used. Local-to-cloud fallback is never automatic (PRV-02, PRV-14).

### 9.4 Tools

- Tools wrap `reporting.public.queries` functions with fixed Pydantic arguments.
- No tool takes an owner argument. The owner comes from the run's `Principal`.
- Tool results are stored with filters, FX basis, and as-of time.
- No tool writes outside the `ai` schema.

### 9.5 Hybrid retrieval

`documents.public.queries.hybrid_search` runs one SQL statement:

1. Keyword candidates: `websearch_to_tsquery`, ranked by `ts_rank_cd`, top 50.
2. Vector candidates: the active index version's partial HNSW index, with `hnsw.iterative_scan` turned on for filtered queries, top 50.
3. Reciprocal Rank Fusion with `k = 60` over ranks only (HYR-03). No raw score comparison.
4. Return the top *N* chunks with citation metadata (HYR-07).

Both candidate sets read `documents.searchable_chunks` under RLS (RAG-02).

**R1 retrieval sources (AD-28; PRD Section 11.2).**

| **Source**          | **How the AI reaches it**                                                                                                |
|---------------------|--------------------------------------------------------------------------------------------------------------------------|
| User documents      | Hybrid retrieval over owner chunks.                                                                                      |
| Product help        | Versioned Markdown in `backend/src/kanakku/modules/documents/help/`. Indexed at deploy as system chunks (Section 7.8). Also serves UX-06. |
| Transaction records | Structured tools only: `reporting.search_transactions` (full-text search plus filters) and the aggregate tools. Not embedded. |
| Reference documents | Later. Only after licensed content exists.                                                                               |

### 9.6 Langfuse

- The Langfuse SDK and LangChain callback handler, with a `mask` function from `kernel/redaction.py` (LF-02).
- Sampling, a bounded queue, and a 2-second flush timeout. When the queue is full, traces are dropped.
- If the `obs` profile is off, tracing is disabled and AI still works (AI-12, REL-08).

### 9.7 Voice (pending decisions in Section 17)

- `assistant/voice/` defines an adapter:
  - `create_session(principal)` returns a short-lived credential and endpoint (PRV-03).
  - Incoming events: `transcript.final`, `user.interrupt`, `session.closed`.
  - Outgoing commands: `say`, `stop`.
- Audio flows between the browser and the voice stack over WebRTC. Control uses a DataChannel, with WebSocket as the fallback (FRE-09).
- `ai.voice_sessions` has a unique active row per owner, which enforces one session at a time (VOI-08).
- No audio is stored (VOI-09).

### 9.8 Evaluation harness

- `backend/tests/ai_eval/` holds versioned synthetic datasets and runners, covering the PRD Section 11.8 list.
- CI uses fake models. Local-model smoke runs are separate (IT-06).
- Every report records the model, prompt, tool, embedding, and index versions (LF-04, IT-21).

## 10. Frontend

### 10.1 Stack

| **Concern**    | **Choice**                                                                     |
|----------------|--------------------------------------------------------------------------------|
| Build and language | Vite, React, TypeScript strict                                             |
| Routing and URL state | TanStack Router, with search params validated by Zod (AD-19)            |
| Server data    | TanStack Query, never persisted (FRE-06)                                       |
| UI state       | Zustand: UI and real-time state only (FRE-02)                                  |
| Forms          | React Hook Form with Zod resolvers                                             |
| API client     | `packages/api-client`, generated by `@hey-api/openapi-ts`. CI fails on drift (FRE-05) |
| UI primitives  | Radix-based components (shadcn/ui) with Tailwind CSS                           |
| Tests          | Vitest, React Testing Library, Playwright, axe-core                            |

### 10.2 Folder layout

```
apps/web/src/
  app/          # router, providers, query client, error boundary, layout
  routes/       # route tree, one folder per page area (PRD Section 12.1)
  features/     # ledger/ transactions/ imports/ planning/ debt/ reports/ today/
                # assistant/ documents/ settings/ auth/ notifications/
                #   each: components/ hooks/ queries.ts forms.ts
  shared/
    ui/         # accessible design-system wrappers
    api/        # client setup: CSRF header, idempotency keys, problem-details mapping
    money/      # decimal-string formatting
    realtime/   # SSE client (Last-Event-ID), WebRTC session
    stores/     # Zustand slices
  sw/           # service worker: Web Push only, no API caching
```

Features never import each other's internals. ESLint boundary rules enforce this, mirroring Section 6.3.

### 10.3 Rules

- **Money in the UI.**
  - The UI receives decimal strings and formats them with `Intl.NumberFormat`, which treats string input as an exact decimal.
  - Editing hints such as "remaining to split" use a decimal library, never `Number`.
  - The server re-validates everything (FRE-03).
- **Idempotency.** The client wrapper creates one `Idempotency-Key` per logical operation and keeps it in the mutation's variables, so retries reuse it.
- **Errors.** Problem details map to field errors with `setError`. Unknown errors show a safe message and the correlation ID.
- **Consistent widgets.** The dashboard loads from one endpoint that computes all widgets in one database snapshot, so the numbers agree with each other (DSH-05).

### 10.4 Accessibility

WCAG 2.2 AA (UX-02). Charts have text summaries (UX-04). Playwright runs axe-core on each core route in CI.

## 11. Security Architecture

### 11.1 Exposure by phase

| **Phase**  | **Reachable from**              | **TLS**                                                                                  |
|------------|---------------------------------|------------------------------------------------------------------------------------------|
| 1, laptop  | The laptop only (`127.0.0.1`)   | Caddy `tls internal` for `kanakku.localhost`. Trust the local CA once.                     |
| 2, home    | VPN members only                 | Certificate for the VPN hostname. For example, Caddy's Tailscale integration for `*.ts.net`. |

The home machine opens no inbound port to the internet in either phase.

### 11.2 Authentication and sessions

- **Owner account.** Created with `cli.py create-owner`. There is no sign-up route (AD-23).
- **Password.** Argon2id with `argon2-cffi` (SEC-04).
- **MFA.** Sign-in needs a TOTP code or one unused recovery code. The TOTP secret is encrypted with AES-GCM under a subkey of the app key (Section 11.5). Ten single-use recovery codes are stored as Argon2id hashes. A TOTP step can be used once, at sign-in or at step-up, and a used step cannot be replayed.
- **Before a session exists**, the API reaches the identity tables only through `SECURITY DEFINER` functions that `kanakku_api` may execute and nothing else may: `identity.signin_lookup`, `signin_throttle_state`, `record_signin_failure`, `signin_recovery_codes`, `open_session`, and `resolve_session`. Their expected refusals have their own SQLSTATE: `KP001` (TOTP step already used), `KP002` (recovery code already used), and `KP003` (the credentials changed after sign-in read them, AD-35). The API turns all three into the one error `Sign-in failed.`, after it records the failure.
- **Session.**
  - An opaque 256-bit token in cookie `__Host-kp_session` with `Secure`, `HttpOnly`, `SameSite=Lax`, and `Path=/`.
  - The database stores only its SHA-256 hash.
  - Default timeouts: 30 minutes idle and 12 hours absolute. Both are configurable (`KANAKKU_SESSION_IDLE_MINUTES`, `KANAKKU_SESSION_ABSOLUTE_HOURS`). Each request that finds a valid session moves its idle clock.
  - Changing the password, MFA, or recovery codes revokes all other sessions (SEC-05) and increments the credential version (AD-35). Signing in with a recovery code also revokes all other sessions (ACC-02).
- **Step-up.** Password and TOTP again. A step-up opens a window of 5 minutes on the current session (`STEP_UP_WINDOW`), and it uses up the TOTP step it matched, so the owner waits for the next code before the next sign-in or step-up. M0 requires it for password change, recovery-code regeneration, and TOTP re-enrolment. Later it also covers export, provider approval, and restore (SR-32).
  - A recovery code never passes step-up. A session opened with a recovery code passes step-up only with a TOTP code. So an owner who lost the authenticator can sign in, but cannot change the password, regenerate the recovery codes, or re-enrol TOTP. The owner should keep an offline copy of the TOTP secret that `create-owner` shows once, next to the recovery codes, and add it to a new device. The owner should replace that copy after every re-enrolment (`documents/runbooks/deploy-phase1.md`).
  - Open item: whether an admin command may reset the TOTP secret after a lost authenticator is an owner decision. Until the owner decides, there is no such command.
- **CSRF.**
  - A token bound to the session, sent in the `X-CSRF-Token` header. It is `base64url(HMAC-SHA256(csrf key, session token))` without padding. The server stores nothing for it and compares in constant time. The csrf key is the app-key subkey with the label `csrf` (Section 11.5).
  - `Origin` must equal the configured origin on every state-changing request (SEC-06).
- **The gate.** One dependency (`platform/web/gate.py`) runs in front of every route except the health routers. For each request it runs these checks in order, and the first failure ends the request:
  1. `Origin` must equal the configured origin on an unsafe method. This applies to public routes too.
  2. A public route needs no session. `PUBLIC_ROUTES` holds `POST /api/v1/auth/sign-in`, `GET /health/live`, and `GET /health/ready`. The two health routers skip the gate, so in practice only sign-in passes through this step. Maintenance mode still blocks its unsafe methods.
  3. Any other route needs the session cookie.
  4. The cookie must name a valid session. A missing, unknown, revoked, idle, or expired session all give the same `401`.
  5. An unsafe method needs the CSRF token.
  6. In maintenance mode an unsafe method gets `503`, except `POST /api/v1/auth/sign-out`.

  A route is public by its method and its route template, never by the URL path that the client sent.
- **Throttling.** Every failed sign-in or step-up in the last 15 minutes counts, whatever login was typed. The first 5 failures cost nothing. Failure 6 waits 1 second, and the wait doubles with each further failure, up to 900 seconds. The count lives in PostgreSQL (`identity.signin_attempts`, which stores a keyed hash of the login, never the text). A throttled attempt gets `429` with `Retry-After`, and it is audited but not counted. M0 writes an audit event for each failure. The security notice that PRD NOT-04 asks for arrives with the notifications module in M2 (DELIVERY Appendix C) (AD-17, SEC-07).

### 11.3 Authorization

- Owner scope comes only from the session (Section 7.8).
- A record owned by someone else returns `404`, the same as a missing record.

### 11.4 Database roles

| **Role**             | **Rights**                                                                                                                 |
|----------------------|----------------------------------------------------------------------------------------------------------------------------|
| `kanakku_migrator`   | Owns schemas and objects. Runs DDL. `BYPASSRLS`. Used only by `migrate` and admin CLI.                                      |
| `kanakku_api`        | DML on finance tables except posted ledger rows. `EXECUTE` on `ledger.post*` and on the six `identity` sign-in and session functions (Section 11.2). Column grants on `ai.drafts` and on the credential columns of `identity.owners` and `identity.sessions`. `INSERT` on `audit.events`. |
| `kanakku_ai`         | `SELECT` on `reporting_ai` views and `documents.searchable_chunks`. DML on the `ai` schema. Nothing else (SEC-14).           |
| `kanakku_indexer`    | Document state, extractions, chunks, embeddings. `EXECUTE` on the index-creation function.                                  |
| `kanakku_worker`     | Import staging, notifications, job state. No ledger write rights.                                                           |
| `kanakku_dispatcher` | `ops.outbox_events` and `ops.jobs` only.                                                                                    |
| `kanakku_backup`     | `pg_read_all_data` and `BYPASSRLS`. Read only.                                                                              |
| `langfuse`           | Its own database only.                                                                                                     |

- No runtime role is a superuser or a table owner (CMP-05).
- `audit.events` grants `INSERT` and `SELECT` only (AUD-02).
- Each role has its own password and statement timeout.

### 11.5 Secrets and encryption

- **Secrets.**
  - Compose secrets are files under `infra/secrets/<env>/` (git-ignored), created by `infra/scripts/setup_secrets.py` (`make setup-secrets`, CMP-04). The directory is mode `0700` and each file is mode `0640` (AD-36).
  - Compose mounts a file secret with its host owner, group and mode, and ignores `uid`, `gid` and `mode` for file secrets. So a container user reads a file only through the normal permission bits. `api` and `migrate` run as uid 10001 and join the file group with `group_add: [${KANAKKU_SECRETS_GID}]`, which the env file sets to `id -g` of the user who ran the setup. `postgres` starts as root, copies its secrets into the tmpfs `/run/kanakku-secrets` (owner `postgres`, files `0400`), and then drops privileges (`infra/postgres/entrypoint.sh`). The `0700` directory keeps other host users out. Before `make up` and `make dev` start a stack, `infra/scripts/check_secret_access.py` applies these rules to the real files and stops with the fix if a service could not read one.
  - They cover one password per database role, the app encryption key, VAPID keys, SeaweedFS keys, the off-site S3 credentials and restic password (`backup-runner` only), and Langfuse keys. M0 creates the superuser password, the seven role passwords, and the app key.
  - **Key hierarchy.** The app key file holds lines of the form `<version>:<base64 of 32 bytes>`. The highest version is the current one, and older versions stay readable until their data is sealed again. A ring key never serves two purposes. Each purpose derives its own 32-byte subkey with HKDF-SHA256, with no salt and `info = "kanakku/" + label` (`derive_key` in `platform/security/crypto.py`). The labels in use are:
    - `seal`: the AES-256-GCM key for sealed fields. It is derived from each ring key, so every key version has its own. A sealed blob is one version byte, a 12-byte random nonce, then the ciphertext and the 16-byte tag. The caller must pass non-empty associated data that binds the blob to its owner and field (for example `owner_id.bytes + b"/totp"`).
    - `csrf`: the HMAC key of the CSRF token (Section 11.2). It is derived from the current key.
    - `login-fingerprint`: the HMAC-SHA256 key that turns a typed login into the 32-byte hash stored in `identity.signin_attempts`. It is keyed so that a password typed into the login field cannot be recovered from a backup with a dictionary. It is derived from the current key.
    - `csrf` and `login-fingerprint` follow the current key, so a new key version changes them. A CSRF token issued earlier no longer matches (`GET /api/v1/auth/session` returns a new one), and old login fingerprints no longer match new ones. A new label needs a line here.
  - Keep the app encryption key and the restic password in an offline copy too, such as a password manager. Never store them inside the backup they protect (RCV-03).
- **At rest.**
  - Full-disk encryption on the host is required.
  - Restricted-class fields (TOTP secrets, push keys, provider tokens) are also encrypted at the application level.
  - Backups are encrypted by restic before upload.
- **In transit.** HTTPS at the edge. Internal traffic stays on internal Docker networks. Inference traffic to a separate GPU host in Phase 2 uses TLS and an API key.

### 11.6 Files and parsers

- **Size limits** at three layers: Caddy, API streaming, and worker (OBJ-06).
- **Type checks.** The file signature must match the declared type. ClamAV scans every file through the `clamd` socket, and the file stays quarantined on any scan error (AD-20).
- **Parser sandbox.**
  - Parsers run in a subprocess with CPU, memory, and time limits, on a network-isolated container.
  - XLSX uses `openpyxl` with `read_only=True`, `data_only=True`, `keep_links=False`, and `defusedxml` installed. No formulas, macros, or links run (IMP-09).
  - SVG is rendered only by `resvg`, with no network and an empty resource directory.
- **Downloads.** Served only through the API, after an owner check, with:
  - `Content-Disposition: attachment`
  - `X-Content-Type-Options: nosniff`
  - `Content-Security-Policy: sandbox`
  
  SVG originals are never rendered inline. Previews are server-rasterized PNGs.
- **CSV export.** Escape formula characters (RPT-02).

### 11.7 Browser hardening (Caddy headers)

- **CSP:** `default-src 'self'; script-src 'self'; connect-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'`. Adjust for the voice origin when it is known.
- **Styles.** The CSP has no `style-src`, so it falls back to `default-src 'self'`. Styles come from the bundled stylesheet only, and the bundle adds no `<style>` element at runtime (AD-34).
- **Other headers:** `Referrer-Policy: no-referrer`, `Permissions-Policy: microphone=(self), camera=(self), geolocation=()`, and HSTS.

### 11.8 Egress control

- Only containers on the `egress` network can reach the internet.
- `platform/http` also enforces a host allowlist: the Frankfurter MCP host, known push-service hosts, the off-site S3 endpoint, and the ClamAV mirror.
- Optional Phase 2 hardening: an allowlisting forward proxy.

### 11.9 Containers and supply chain

- **Containers.**
  - Run as non-root with `cap_drop: [ALL]` and `no-new-privileges`.
  - Use a read-only root filesystem where possible.
  - Pin images by digest.
- **Dependencies.** Locked with hashes (`uv.lock`, `pnpm-lock.yaml`).
- **CI scans.** `pip-audit`, `pnpm audit` or OSV-Scanner, Trivy on images, Bandit or Semgrep, and gitleaks (SEC-11, MNT-05).

## 12. Reliability and Error Handling

### 12.1 Error model (AD-18)

| **Error type**         | **HTTP** | **Example**                                              |
|------------------------|----------|----------------------------------------------------------|
| `ValidationFailed`     | 422      | Bad field. Includes `errors[]` with field paths.         |
| `IdempotencyKeyReused` | 422      | Same key, different request.                             |
| `Unauthenticated`      | 401      | No valid session, or a failed sign-in (`Sign-in failed.`, one message for every cause). |
| `StepUpRequired`       | 401      | The action needs a step-up in the last 5 minutes (`step_up_required`). |
| `Forbidden`            | 403      | Only for a failed CSRF or `Origin` check (`csrf_failed`, `origin_mismatch`). A record that is not yours is `NotFound`. |
| `NotFound`             | 404      | Missing, or not owned.                                   |
| `Conflict`             | 409      | Stale `If-Match`, second reversal, stale draft version.  |
| `PreconditionRequired` | 428      | Update without `If-Match`.                               |
| `RateLimited`          | 429      | Includes `Retry-After`.                                  |
| `Unavailable`          | 503      | Maintenance mode or a dependency down. Includes `Retry-After`. |
| `Unexpected`           | 500      | Generic message plus correlation ID. Details only in logs. |

- The body is `application/problem+json` with `type`, `title`, `status`, `code`, safe `detail`, `correlation_id`, and optional `errors`.
- Domain code raises typed errors. Only `platform/web` turns them into responses.
- Workers classify errors as retryable, permanent, or uncertain.

### 12.2 Timeouts and retries (starting defaults, tune after measurement)

| **Call**                         | **Timeout**                         | **Retries**                                |
|----------------------------------|-------------------------------------|--------------------------------------------|
| API statement (default)          | 5 s                                 | None. The transaction fails cleanly.       |
| Report and dashboard statements  | 15 s                                | None                                       |
| Import commit statement          | 120 s                               | Client retries with the same key           |
| AI role statement                | 3 s                                 | None                                       |
| LLM first token / total (interactive) | 20 s / 120 s                   | 0                                          |
| Embedding batch (job)            | 60 s                                | 3, exponential backoff with jitter         |
| OCR page (job)                   | 120 s                               | 2                                          |
| Frankfurter MCP                  | 10 s                                | 3                                          |
| Web Push                         | 10 s                                | 3                                          |
| ClamAV scan                      | 60 s                                | 2, then the file stays quarantined         |
| SeaweedFS operation              | 30 s                                | 3 (idempotent operations only)             |
| Langfuse flush                   | 2 s                                 | 0. Drop on overflow.                       |

Inference and FX clients use a circuit breaker. It opens after 5 consecutive failures and tries again after 30 seconds.

### 12.3 Degradation matrix

| **Down**        | **Effect**                                                                                   |
|-----------------|----------------------------------------------------------------------------------------------|
| PostgreSQL      | API returns 503. Nothing else is safe.                                                       |
| Redis           | Posting and reads work. Jobs wait in `ops.jobs` and dispatch when Redis returns.              |
| SeaweedFS       | Upload, download, and export fail clearly. Ledger, reports, and AI questions on data work.    |
| ClamAV          | Uploads stay quarantined. Everything else works.                                              |
| Inference       | AI and OCR fail safely with manual paths. Finance works (PRV-12).                             |
| Langfuse        | Traces drop. AI works.                                                                       |
| Frankfurter     | Manual FX works. Reports show stale or missing rates (AT-50).                                 |
| A worker queue  | Only that queue's work waits. Other queues continue (JOB-07).                                |

### 12.4 Health, restart, and maintenance

- Every service exposes `/health/live` (process) and `/health/ready` (dependencies, migrations at head) (CMP-07).
- Compose uses health checks, `restart: unless-stopped`, and `depends_on` with `service_healthy` or `service_completed_successfully` for `migrate`.
- **Maintenance mode** (`ops.maintenance`): writes return 503 with `Retry-After`, and reads keep working. Backup windows and restores use it (RCV-04).
- **Nightly checks:**
  - ledger balance per posting
  - balance rebuild sample
  - object reconciliation (OBJ-09)
  - index consistency
  - stalled jobs
  
  Each failure becomes a security or ops notice (Section 15.3 of the PRD).

### 12.5 Logs, metrics, alerts

- **Logs.** Structured JSON to stdout. Each line carries the correlation ID taken from Caddy's request ID, which also passes into job rows and traces. A redaction processor allows only known-safe keys. Docker log rotation is on.
- **Metrics.** A Prometheus `/metrics` endpoint on the internal network for `api`, `ai`, the workers, and the dispatcher. The optional `obs` profile can add Prometheus and Grafana.
- **Alerts.** Delivered as in-app notices and Web Push, so they work on the laptop with no extra stack. An off-host "dead man's switch" for failed backups is an open item (Section 17).

## 13. Performance

### 13.1 Techniques

- **Lists.** Keyset pagination on `(financial_date desc, id desc)` with a maximum page size of 200 (TXN-06, CON-04).
- **Covering indexes** for core paths: journal lines by account and date, postings by date, and a GIN `tsvector` over description, payee, and note for text search (TXN-05).
- **Aggregation.** Aggregates run in SQL (`GROUP BY`), never in Python loops. The dashboard runs in one `REPEATABLE READ` transaction and one round trip.
- **Plans.** CI integration tests check `EXPLAIN` plans for core list queries, so no unbounded sequential scan slips in (SCL-03).
- **Queues.** Celery prefetch 1, separate queues, and OCR concurrency 1 on the laptop, so heavy work never starves imports or the API.
- **PostgreSQL tuning for the laptop.** `shared_buffers` about 1 GB, with `maintenance_work_mem` raised during HNSW builds.
- **HNSW.** Start with `m=16`, `ef_construction=64`, then tune `ef_search` with the evaluation set (PER-06).
- **Frontend.** Route-level code splitting, virtualized long tables, and a sensible `staleTime` per query.

### 13.2 Connection budget

| **Pool**                                  | **Connections** |
|-------------------------------------------|-----------------|
| `api` pool                                | 10              |
| `ai`                                      | 5               |
| Each worker                               | 2               |
| `dispatcher`                              | 2               |
| `backup-runner`                           | 2               |
| Langfuse                                  | 10              |
| **Total, with `max_connections = 100`**   | **about 45**    |

PgBouncer is not needed.

## 14. Deployment and Operations

### 14.1 Compose files and profiles

| **File**                           | **Purpose**                                                                                   |
|------------------------------------|-----------------------------------------------------------------------------------------------|
| `infra/compose/compose.yaml`       | All services. Core needs no profile. `ai`, `obs`, and `voice` are profiles (AD-06).            |
| `infra/compose/compose.dev.yaml`   | Vite dev server behind Caddy, source mounts, debug ports on `127.0.0.1`, synthetic seed data.  |
| `infra/compose/compose.test.yaml`  | Disposable stack for integration tests.                                                        |
| `infra/compose/env/*.env`          | Per-host settings: bind address, hostname, TLS mode, inference URLs, resource limits.          |

Planned `make` targets:

| **Group**  | **Targets**                                                                  |
|------------|------------------------------------------------------------------------------|
| Run        | `up`, `up-ai`, `up-all`, `dev`, `down`                                       |
| Setup      | `migrate`, `create-owner`, `fetch-models`, `setup-secrets`                   |
| Operations | `backup-now`, `restore`, `verify`                                            |
| Code       | `gen-client`, `lint`, `typecheck`, `test-unit`, `test-int`, `test-e2e`, `ci` |

### 14.2 Environments on one laptop

- Development and production run as separate Compose projects, `kanakku-dev` and `kanakku-prod`.
- They use separate volumes, ports, secrets, and hostnames, for example `dev.kanakku.localhost`.
- Development holds synthetic data only (PRD Section 14.4). Never point development at production volumes.

### 14.3 Resource ceilings (Phase 1 defaults, 16 GB laptop)

| **Group**               | **Ceilings**                                                                                                     |
|-------------------------|------------------------------------------------------------------------------------------------------------------|
| core                    | PostgreSQL 2 GB, ClamAV 1.5 GB, SeaweedFS 512 MB, Redis 256 MB, API 512 MB, each worker 384 MB (documents 1 GB), others 128 to 512 MB |
| ai                      | `ai` 1 GB, plus model servers sized by the chosen models. An 8B-class LLM at 4-bit needs roughly 5 to 6 GB.         |
| obs                     | Langfuse web and worker about 1.5 GB, ClickHouse about 2 GB or more                                               |

Core fits on the laptop. Core plus `ai` plus `obs` will not perform well on a 16 GB machine without a GPU. Plan to run AI on the Phase 2 hardware, or turn on one AI feature at a time on the laptop (Section 17).

### 14.4 Backup and restore (AD-16, AD-22)

**Nightly at 02:00 local.** If the laptop was off, the job runs on wake through the schedule catch-up. Until M3 adds SeaweedFS, steps 3 and 5 cover the database only (AD-30).

1. Turn maintenance mode on. Writes pause, typically for under a minute (RCV-01).
2. Run `pg_dump -Fc` on `kanakku`.
3. Write the object inventory and manifest: schema version, app version, git commit, row counts, and object checksums.
4. Turn maintenance mode off.
5. Copy every object in the inventory. Object-deletion jobs are held by a `backup_in_progress` lock until the upload ends, so every listed object still exists.
6. Run `restic backup` to the off-site S3 repository (RCV-03).
7. Run `restic forget --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune` (RCV-11).
8. Run `restic check --read-data-subset` and restore one random object to verify its checksum (RCV-09).
9. Record the result. Any failure creates an alert.

A local second copy, such as an external drive, is optional and never replaces the off-site copy (RCV-14).

**Restore (`make restore`).**

1. Start on a clean host in maintenance mode.
2. Restore PostgreSQL, then the objects.
3. Apply the deletion manifest (RCV-12).
4. Verify ledger invariants, idempotency records, inventory, and checksums (RCV-05).
5. Rebuild indexes if needed (RCV-06).
6. Turn maintenance mode off.

Run a restore drill every three months (RCV-13).

### 14.5 Phase 2 move (laptop to home server)

The move is a restore drill (RCV-13):

1. Prepare the home machine: Docker, the VPN, and full-disk encryption.
2. Copy the secrets over a secure channel, or from the offline copy.
3. Take a final backup on the laptop.
4. Run `make restore` on the home machine.
5. Verify (Section 14.4, restore step 4).
6. Switch to `env/home.env`, which holds the VPN bind address, the VPN certificate, and the inference URLs (GPU).
7. Turn maintenance mode off.
8. Stop the laptop production stack.

## 15. Testing Architecture

| **Folder**                     | **Tools**                                                  | **PRD gates**                              |
|--------------------------------|------------------------------------------------------------|--------------------------------------------|
| `backend/tests/unit`           | pytest; no database, network, or model calls               | UT-01, UT-03 to UT-06, UT-08, UT-09        |
| `backend/tests/property`       | Hypothesis                                                 | UT-07, money, FX, recurrence               |
| `backend/tests/integration`    | pytest against `compose.test.yaml`: real PostgreSQL, Redis, Celery, SeaweedFS | IT-01 to IT-05, IT-07, IT-11 to IT-13, IT-17, IT-19, IT-20, IT-24, IT-25 |
| `backend/tests/contract`       | OpenAPI snapshot. The client regeneration diff runs in `make test-contract`. The Schemathesis run needs the database, so it lives in `backend/tests/integration/api` | CON-08, IT-19 |
| `backend/tests/ai_eval`        | Versioned synthetic sets, fake and local models            | Section 11.8 of the PRD, IT-06, IT-21, IT-22 |
| `backend/tests/recovery`       | Backup and restore drills (scheduled, not every commit)    | IT-15, IT-16, IT-23                        |
| `apps/web` (unit and e2e)      | Vitest, RTL, Playwright, axe-core                          | UT-02, IT-08, IT-09, IT-14, IT-18, IT-26   |

**Isolation (IT-07).**

- Each pytest-xdist worker gets its own database, created from a migrated template (`CREATE DATABASE ... TEMPLATE`).
- Each worker also gets its own Celery queue names and its own SeaweedFS bucket prefix.

**CI gates, in order.**

1. Lint: ruff and ESLint.
2. Types: mypy strict or pyright strict, and `tsc --noEmit`.
3. Boundaries: import-linter and ESLint boundaries.
4. Unit and property tests.
5. Contract tests and client drift.
6. Integration tests.
7. Security scans.
8. Image build.
9. End-to-end tests.

`make ci` runs the same gates locally, and the `ci` target of the `Makefile` holds the exact order. It adds `check-gitignore`, `lint-infra` (the Compose policy, SR-30), `check-design-bundle` (DS-20), `check-style-injection` (SR-24), and the acceptance-coverage report (`infra/scripts/at_report.py`). `.github/workflows/ci.yml` runs the same gates as four jobs: `checks`, `integration`, `security`, and `e2e`.

## 16. Build Order

The order follows PRD milestones DLV-01 to DLV-08. Each milestone ends with its PRD gates passing.

| **Milestone** | **Content**                                                                                                                         |
|---------------|-------------------------------------------------------------------------------------------------------------------------------------|
| M0 Foundation (DLV-01) | Repo skeleton, Makefile, core Compose, Caddy TLS, roles, RLS scaffold, migrations, error model, audit writer, identity (owner, MFA, sessions, CSRF), CI gates. |
| M1 Financial core (DLV-02) | Currency, manual FX, ledger functions and trigger, accounts, transactions, transfers, reversals, reconciliation, idempotency, basic reports and dashboard. Outbox table from day one. Database backup to off-site storage with a passing restore test (AD-30). |
| M2 Daily planning (DLV-03) | Dispatcher, jobs, Beat scan, recurrence, subscriptions, bills and income, budgets, goals, loans, remittances, Today view, in-app notices. |
| M3 Files and jobs (DLV-04) | SeaweedFS lifecycle, ClamAV, CSV and XLSX import, document pipeline without OCR, Frankfurter adapter, Web Push, full coordinated backup with objects. |
| M4 AI (DLV-05) | Inference servers, gateway, provider registry, OCR, chunking, embeddings, hybrid retrieval, `ask`, `capture` (text), `setup`, Langfuse, evaluation harness. |
| M5 Voice (DLV-06) | Voice proof of concept with two local stacks (EVL-04), then the adapter and integration.                                     |
| M6 Hardening (DLV-07) | Performance runs, security review, accessibility audit, restore drill, runbooks.                                         |
| Phase 2 move | Any time after M1, when the home machine is ready (Section 14.5).                                                             |
| Flutter (DLV-08) | After web R1 gates pass.                                                                                                    |

**Real data rule (AD-30).** Real financial data enters the production stack only after the M1 backup passes a restore test. From then on, migrations are forward-only (Section 7.9).

## 17. Open Items and Required PRD Changes

### 17.1 Open items

| **Item**                                   | **Needed by** | **Who decides**             | **Notes**                                                                   |
|--------------------------------------------|---------------|-----------------------------|-----------------------------------------------------------------------------|
| Local LLM server and model                 | M4            | Owner, after EVL-01         | Any server with an OpenAI-compatible API fits AD-05.                         |
| Embedding model and dimensions             | M4            | Owner, after EVL-02         | Decides the first index version.                                            |
| Realtime voice stack                       | M5            | Owner, after EVL-04         | The adapter shape is in Section 9.7.                                        |
| Off-site S3 service and region             | M1            | Owner                       | restic supports any S3-compatible service. Needed early because of AD-30.   |
| Phase 2 hardware (GPU or not)              | Before AI on private data at usable speed | Owner | Section 14.3.                                                    |
| ClamAV on the laptop (about 1.5 GB RAM)    | M3            | Owner                       | Required by OBJ-05. Alternative: start ClamAV only during scans.             |
| Off-host alert for failed backups          | M3            | Owner                       | The PRD names no external alert provider.                                    |
| Session timeouts                           | M0            | Owner                       | Defaults: 30 minutes idle, 12 hours absolute.                                |
| Python version                             | M0            | Builder                     | 3.14 (native `uuid.uuid7`), or newer once every pinned dependency supports it. |

### 17.2 PRD changes (applied in PRD version 0.7)

1. **Section 2.2:** remove "Household or advisor sharing" and "Public multi-tenant service" (AD-01).
2. **Baseline Choices, Deployment row:** state Phase 1 on a laptop and Phase 2 on a home server over a private VPN, with no public exposure (AD-03).
3. **CMP-01:** add `caddy`, `migrate`, `clamav`, `backup-runner`, and the inference servers to the Compose topology.
4. **Section 8.2:** the sentence "Add external object storage only if file volume or deployment needs it" conflicts with the SeaweedFS baseline. Reword it.
5. **RCV-01:** clarify that writes pause for the database dump and object inventory, and that object copy runs after the window while deletions are held (Section 14.4).
6. **FX-01 and AT-02:** "display amount" is computed at report time from stored values and rates, not stored (AD-24).
7. **PRD 11.2:** list product help as an R1 source, keep transaction records tool-only, and move reference documents to Later (AD-28).
8. **PRD 7.1, Ledger row:** "append-only after posting" covers postings and journal-line money values. Category, payee, tags, and note are versioned labels with history (AD-33).

### 17.3 Left to the builder

- Exact library versions, chart library, and visual design.
- Chunk size and overlap, HNSW tuning, and the final timeout numbers after measurement.
- Column-level detail beyond the sketches in Section 7.
- Concrete API route list, following the rules in Sections 8 and 12 and PRD Section 13.
