# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository state

Kanakkupilla is a single-user personal finance web app (multi-currency ledger, debt, savings, remittances, AI-assisted capture and analysis). **No code exists yet.** The repo holds only [documents/PRD.md](documents/PRD.md) (v0.6, ~1,650 lines), which is the single source of truth for scope, rules and acceptance tests. There are no build, lint or test commands to run. Do not invent them. Test tooling is planned in PRD §14.2 (pytest, Vitest + React Testing Library, real PostgreSQL/Redis/Celery for integration tests).

Read the PRD section you are working in before changing code or the document. Key sections: §6.4 and §6.5 (ledger invariants, multi-currency journal), §8 (architecture), §8.7 (jobs and outbox), §10.4 (provider governance), §11 (AI/RAG), §13.4 (API concurrency), §14.2 (test gates), §17 (open decisions).

## Editing the PRD

- Style is Simplified Technical English: short sentences, active voice, consistent terms. "Must" means required, "Should" means important, "May" means optional.
- Requirements are table rows with a stable ID (`LED-03`, `JOB-04`, `AIV-06`, ...), a release (R1 or Later) and a testable acceptance check. Cite and reuse IDs. Do not renumber them.
- Do not invent providers, countries, limits or launch dates. Unknowns go in §17 (Open Decisions) as open items. Exact local models, voice stack, regions and the off-site backup service are all still open.
- A content change should add a row to the version history in the Document Control table and bump the version and date in the header table.

## Planned architecture (PRD §8)

The design rests on a few rules that span many modules. Keep them intact when implementing.

**One financial write path.** The FastAPI financial API is the only thing that can post to the ledger. The AI service, Celery workers, dispatcher, imports and OCR can only produce drafts or staging results. A confirmed draft becomes a posting only through a FastAPI command with an idempotency key. LangChain, LangGraph and Langfuse stay inside the Python AI/worker modules, and the core finance modules must not depend on them (LC-01).

**Components** (Docker Compose, single host):

- React/TypeScript web client.
- FastAPI financial API.
- A separate Python AI service (LangChain and LangGraph) with a read-only DB role.
- A Python outbox dispatcher.
- Celery workers on separate queues for imports, documents, notifications and maintenance.
- Exactly one Celery Beat process.
- PostgreSQL with FTS and pgvector.
- Redis (broker only).
- SeaweedFS for objects.
- Local Langfuse.

Flutter mobile comes after web R1 and reuses the API contracts. Do not duplicate ledger, FX, loan or AI validation logic in clients.

**Ledger is the source of truth** (§6.4 and §6.5):

- A posting has a fixed ledger currency. Display currency is a view setting only, and changing it never changes a posting.
- Journal lines store both account-currency and ledger-currency values, plus the original amount, currency and FX evidence (rate, date, source, convention).
- Each line has a non-negative debit or credit, never both. Ledger-currency debits must equal credits, enforced in PostgreSQL (posting function or deferred constraint trigger), not only in the API.
- Posted entries are never updated or deleted. Corrections are linked reversals that reuse the original stored values and never fetch a new market rate.
- Cross-currency differences and rounding residuals get explicit visible journal lines.
- Money is fixed-point decimal in storage and arithmetic, and a decimal string in JSON. Never use a float, and never use an LLM for arithmetic.

**Durability and jobs** (§8.7):

- PostgreSQL owns durable jobs, schedules, logical occurrences and the outbox. Redis only carries work, and its loss must never lose committed data.
- A posting, its lines, the idempotency result, the audit event, any required durable job and the outbox event commit in one transaction.
- FastAPI writes outbox rows. Only the Python dispatcher builds Celery messages (using `FOR UPDATE SKIP LOCKED` and leases).
- Delivery is at-least-once, so tasks must be idempotent. Outbox payloads carry IDs and versions, never sensitive content.
- Occurrences are keyed by schedule and planned time, so downtime catch-up creates one job per occurrence rather than one per missed Beat tick.
- Interactive AI and live voice never wait on Celery.

**AI boundary** (§10.4 and §11):

- Inference, embeddings, OCR (PaddleOCR-VL) and Langfuse run locally by default. No automatic fallback from a local provider to a cloud provider (PRV-02, PRV-14). Calls to an unregistered provider or purpose fail closed.
- Model tools are fixed, parameterized, read-only functions with no arbitrary SQL. Owner scope comes from the authenticated session, never from browser, prompt or tool input.
- Retrieval is hybrid: PostgreSQL FTS plus pgvector HNSW, fused by Reciprocal Rank Fusion (never by comparing raw scores). Owner and active-version filters apply inside PostgreSQL.
- LangGraph holds the capture state machine. Only the confirmation state can submit, and confirmation binds to the exact draft version shown on screen. Spoken confirmation alone never posts.
- Core finance must keep working when the AI, Langfuse or the FX provider is down.

**Frontend** (§8.8): TanStack Query owns server data, and Zustand holds only temporary UI and real-time state. Do not do optimistic financial updates. Do not persist financial cache or tokens in browser storage. The TypeScript client is generated from FastAPI's OpenAPI, and CI fails on drift. SSE carries text AI events, and WebRTC carries live audio.

**Documents and storage** (§7.4): SeaweedFS holds the bytes, and PostgreSQL holds metadata, state, extracted text, chunks and embeddings. Object keys are server-generated, and files move through quarantine, validation and active states. Deletion removes a source from retrieval first, then deletes chunks and embeddings, then deletes objects. XLSX and SVG parsing happens in isolation, with no formulas, macros or scripts executed.

**API contract** (§13): a versioned `/api/v1` with cursor pagination, `If-Match` optimistic concurrency, and idempotency keys scoped to owner and operation with a canonical request hash. A timeout means the result is unknown, so retry with the same key, never a new one.
