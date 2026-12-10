**PRODUCT AND ENGINEERING**

# Kanakkupilla

Product Requirements Document

> A clear, secure, and scalable system for accounts, transactions, currencies, debt, savings, remittances, and AI-assisted analysis.

| **Item**        | **Definition**                                                                                                                                                                                                                                                                                            |
|-----------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Document status | Draft for product and engineering review                                                                                                                                                                                                                                                                  |
| Version         | 0.7                                                                                                                                                                                                                                                                                                       |
| Date            | 10 December 2026                                                                                                                                                                                                                                                                                           |
| Product type    | Responsive web application                                                                                                                                                                                                                                                                                |
| Confirmed stack | Web: React + TypeScript, TanStack Query, Zustand, React Hook Form, Zod; API: FastAPI + Python; AI: LangChain, LangGraph, local Langfuse, local model adapters, PaddleOCR-VL, WebRTC, SSE; Jobs: Celery, Celery Beat, Redis; Data: PostgreSQL, pgvector, hybrid retrieval, SeaweedFS; Deployment: Docker Compose; Mobile: Flutter after web R1 |
| Writing style   | Simplified Technical English. Short sentences. Active voice. Consistent terms.                                                                                                                                                                                                                            |

**Drafting rule**

This draft marks proposed choices. It lists unknown items as open decisions. It does not invent providers, countries, limits, or launch dates.

**Contents**

> *This contents list links to the main sections.*

- [1. Purpose and Product Summary](#1-purpose-and-product-summary)

- [2. Scope and Release Plan](#2-scope-and-release-plan)

- [3. Users and Main Flows](#3-users-and-main-flows)

- [4. Functional Requirements](#4-functional-requirements)

- [5. Suggested Additional Features](#5-suggested-additional-features)

- [6. Business Rules and Calculations](#6-business-rules-and-calculations)

- [7. Data Requirements](#7-data-requirements)

- [8. Architecture and Engineering Requirements](#8-architecture-and-engineering-requirements)

- [9. Non-Functional Requirements](#9-non-functional-requirements)

- [10. Security, Privacy, and Compliance](#10-security-privacy-and-compliance)

- [11. AI and RAG Design Requirements](#11-ai-and-rag-design-requirements)

- [12. User Experience and Accessibility](#12-user-experience-and-accessibility)

- [13. APIs and External Integrations](#13-apis-and-external-integrations)

- [14. Testing and Acceptance](#14-testing-and-acceptance)

- [15. Analytics and Observability](#15-analytics-and-observability)

- [16. Risks and Dependencies](#16-risks-and-dependencies)

- [17. Open Decisions](#17-open-decisions)

- [18. Release Acceptance](#18-release-acceptance)

- [Appendix A. Glossary](#appendix-a-glossary)

## Document Control

| **Item**          | **Definition**                                                                                                                                                                                                        |
|-------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Owner             | The user. The user approves requirement changes, release readiness, exceptions, external-provider activation, and post-release decisions.                                                                                                                                                                               |
| Audience          | Product owner, design, frontend, backend, data, AI, security, QA, and operations.                                                                                                                                     |
| Requirement terms | Must means required. Should means important. May means optional.                                                                                                                                                      |
| Release terms     | R1 is the proposed first release. Later means a later release.                                                                                                                                                        |
| Source basis      | User goals and working decisions recorded through version 0.7. No external market or financial data is used.                                                                                                          |
| Approval state    | Version 0.7 records the working product, local-AI direction, selected integration services, hardware, backup, and delivery baselines. Exact local models, regions, and deferred scope remain open in Section 17.                                          |
| Version 0.2       | Confirmed LangChain, Langfuse, Celery, Redis, Python workers, PostgreSQL, and pgvector. Added unit and integration test gates.                                                                                        |
| Version 0.3       | Added draft-first AI text and voice capture, AI-guided setup, daily guidance, recurring income and bills, planned cash left, receipt capture, and Flutter mobile direction.                                           |
| Version 0.4       | Added the FastAPI baseline, multi-currency journal model, SeaweedFS lifecycle, hybrid retrieval, LangGraph, live voice, frontend state, Docker Compose, security, recovery, and system test gates.                    |
| Version 0.5       | Added country-neutral currency scope, hybrid AI privacy, evaluation-led model and voice selection, English-first language scope, loan methods, reference hardware, off-site backup retention, and milestone delivery. |
| Version 0.6       | Assigned document ownership to the user. Selected local generation and embeddings, local-first voice evaluation, Frankfurter MCP for optional FX, CSV and XLSX imports, PDF/TXT/JPEG/PNG/SVG documents, PaddleOCR-VL, and browser and mobile push. |
| Version 0.7       | Recorded single-user scope, laptop-then-home-server deployment through a private VPN, editable transaction labels, report FX basis, R1 retrieval sources, and the coordinated-backup window. See ARCHITECTURE.md. |

## Baseline Choices for This Draft

These baselines combine confirmed user decisions and accepted recommendations. Exact local model versions, service regions, and deferred scope still require the evaluation and approval gates in this document.

| **Area**                   | **Proposed baseline**                                                                                                       | **Reason**                                                                                                 |
|----------------------------|-----------------------------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------|
| Users                      | One personal user. Multi-user scope is dropped.                                                                                                    | Confirmed. Owner checks still protect every record and object.                                             |
| Data capture               | Manual entry and CSV or XLSX imports in R1. Documents support PDF, TXT, JPEG, PNG, and SVG. Bank feeds come later.                                                                  | It avoids provider and country dependencies in R1.                                                         |
| AI hosting                 | Local generation and embeddings on the selected host. Local realtime voice is preferred. External AI needs separate explicit user approval. | Private prompts, documents, embeddings, checkpoints, and traces stay local by default. No silent cloud fallback is allowed. |
| Architecture               | FastAPI modular finance API, separate Python AI service, workers, and Docker Compose.                                       | One financial write path with isolated AI and background work.                                             |
| AI and RAG                 | LangChain, LangGraph, local Langfuse, hybrid retrieval, and draft-first text and live voice.                                | AI prepares changes. Only FastAPI posts confirmed financial entries.                                       |
| Background tasks           | Celery with Redis and a PostgreSQL outbox.                                                                                  | Redis carries work. PostgreSQL keeps durable state.                                                        |
| Data stores                | PostgreSQL, pgvector, and SeaweedFS.                                                                                        | Relational and vector data share ACID controls. SeaweedFS stores original objects.                         |
| Mobile                     | Flutter for iOS and Android after the React web release.                                                                    | The web app comes first. Mobile apps reuse the same API contracts.                                         |
| Deployment                 | Docker Compose. Phase 1 on the owner's laptop. Phase 2 on a home server through a private VPN. No public internet exposure.                                                                 | It matches the single-user scale. Kubernetes is not required.                                              |
| Frontend data              | TanStack Query, Zustand, React Hook Form, Zod, and URL state.                                                               | Server data and temporary UI state stay separate.                                                          |
| Scheduled work             | Celery workers and exactly one normal Celery Beat process.                                                                  | PostgreSQL stores durable schedules, jobs, and outbox state.                                               |
| Country and currency scope | Country-neutral product design. User-enabled standard currencies. Display currency is selected during setup.                | No fixed country or currency list blocks R1. Manual FX supports currency entry.                            |
| Model and voice selection  | Select exact local generation and embedding models through measured evaluation. Evaluate local realtime voice stacks first. | Model quality, safety, latency, and resource use decide the exact configuration.                         |
| Languages                  | English-first UI, voice, and OCR evaluation with a multilingual-ready design.                                               | Other languages need their own passing evaluation corpus.                                                  |
| Reference hardware         | Four modern CPU cores, 16 GB RAM, and SSD or NVMe storage.                                                                  | This is a test baseline, not a minimum capacity claim.                                                     |
| Backup policy              | Nightly encrypted off-site S3-compatible backups with 7 daily, 4 weekly, and 6 monthly retention.                           | The exact backup service and region remain open.                                                           |
| Delivery                   | Milestone-based React web R1 with no invented launch date. Flutter follows after web gates pass.                            | Provider tests and quality gates control readiness.                                                        |
| Automatic FX               | Frankfurter MCP at https://mcp.frankfurter.dev/. Manual FX remains available.                                                | Frankfurter supplies optional dated reference rates. The application performs deterministic conversion.    |
| OCR                        | Local PaddleOCR-VL 0.9B model family. Pin the exact release after evaluation.                                                | OCR stays local and produces draft values only.                                                            |
| Notifications              | In-app notification centre, browser Web Push, and mobile operating-system push.                                              | Push messages contain generic event references. Authenticated views show private details.                  |

## 1. Purpose and Product Summary

### 1.1 Purpose

This PRD defines the product and engineering needs for a personal financial management web app. It gives one source for scope, rules, quality targets, and acceptance tests.

### 1.2 Problem

Financial data can sit in many accounts and countries. Currency conversion can hide the true position. Subscriptions, loans, savings, and remittances need different rules. Separate tools make review and analysis hard.

### 1.3 Product Goal

Build one trusted system for daily financial records and decisions. Show each original amount and its converted value. Let the user ask questions about the data. Keep the user in control of all changes.

### 1.4 Success Outcomes

| **Outcome**           | **Measure**                                                                                               |
|-----------------------|-----------------------------------------------------------------------------------------------------------|
| Complete records      | The user can record all supported accounts, transactions, subscriptions, savings, loans, and remittances. |
| Trusted balances      | Each account can be reconciled to a source statement. Posted entries stay balanced.                       |
| Clear currency values | Each converted value shows the source amount, rate, rate date, and display currency.                      |
| Useful review         | The dashboard shows current balances, cash flow, debt, savings, and due items.                            |
| Traceable AI answers  | Each financial figure in an AI answer links to a query result or source record.                           |
| User control          | The user can export data, restore a backup, and delete AI history.                                        |
| Low-effort capture    | A rough text or voice note becomes a structured draft. The user reviews it before posting.                |
| Daily direction       | The Today view shows what needs attention and the next clear action.                                      |

### 1.5 Product Principles

- Keep one ledger as the source of financial truth.

- Keep original currency values. Never replace them with converted values.

- Use deterministic code for money calculations. Do not use a language model for arithmetic.

- Make posted changes traceable. Use reversals instead of silent deletion.

- Protect each record with user access checks.

- Start with simple modules. Add scale from measured need.

## 2. Scope and Release Plan

### 2.1 R1 Scope

| **Included area**   | **R1 behavior**                                                                                                                                 |
|---------------------|-------------------------------------------------------------------------------------------------------------------------------------------------|
| Access and settings | Secure sign-in, session control, display currency, time zone, and user preferences.                                                             |
| Accounts and ledger | Manual accounts, opening balances, transfers, reconciliation, and balanced entries.                                                             |
| Transactions        | Income, expense, transfer, split, refund, search, filter, and attachments.                                                                      |
| Currencies          | Multiple currencies, stored exchange rates, optional Frankfurter MCP reference rates, manual rate override, and historical values.             |
| Subscriptions       | Recurring items, due dates, reminders, and links to posted payments.                                                                            |
| Planning            | Income and expense reports, budgets, savings goals, and net worth history.                                                                      |
| Debt and remittance | Loan terms, payment schedules, cash remittances, fees, and status.                                                                              |
| Data capture        | Manual entry, CSV and XLSX import, and PDF/TXT/JPEG/PNG/SVG documents with preview, duplicate checks, and rollback.                            |
| AI and RAG          | Questions, analysis, cited answers, guided setup, draft-first text capture, and interruptible live voice with on-screen financial confirmation. |
| Operations          | Export, coordinated PostgreSQL and SeaweedFS backup, restore, audit events, monitoring, retention, and security controls.                       |
| Daily guidance      | Today view, review inbox, recurring income and bills, cash calendar, planned cash left, and plain-language help.                                |

### 2.2 Later Scope

- Direct bank feeds and provider webhooks.

- Cash-flow and debt-payoff forecasts.

- Provider-based anomaly detection and rate alerts.

- Flutter iOS and Android applications after the React web release.

### 2.3 Out of Scope for R1

- Automatic execution of payments, transfers, trades, or loan payments.

- Tax filing, investment advice, credit advice, or legal advice.

- Guaranteed bank coverage in any country.

- Unverified AI answers or autonomous AI changes to financial records.

- Custom accounting for a company.

- Multi-user, household, advisor, or public multi-tenant use. The product serves one owner.

> *Unknown: actual delivery dates, effort, provider budget, additional support staffing, and later bank providers. R1 uses a country-neutral scope and has no fixed launch date until estimates are approved.*

### 2.4 Delivery Milestones

Use milestone readiness instead of a fixed launch date. Do not reduce safety or quality gates to meet a date.

| **ID** | **Requirement**                                                                                            | **Release** | **Acceptance check**                                                                           |
|--------|------------------------------------------------------------------------------------------------------------|-------------|------------------------------------------------------------------------------------------------|
| DLV-01 | Deliver foundation first: Compose, authentication, roles, migrations, audit, and CI.                       | R1          | A clean host passes the foundation deployment and security checks.                             |
| DLV-02 | Deliver the financial core before advanced features.                                                       | R1          | Accounts, journals, currencies, transfers, reversals, and reports pass their invariants.       |
| DLV-03 | Add daily-use planning after the financial core is stable.                                                 | R1          | Budgets, subscriptions, savings, loans, remittances, and Today view use the same ledger rules. |
| DLV-04 | Add files and background jobs after durable command boundaries work.                                       | R1          | SeaweedFS, imports, OCR, outbox, Celery, and reconciliation pass failure tests.                |
| DLV-05 | Add AI and retrieval only after deterministic financial tools are available.                               | R1          | Hybrid retrieval, citations, LangGraph, and local Langfuse pass evaluation.                    |
| DLV-06 | Add live voice after its provider proof of concept and text safety flow pass.                              | R1          | Interruption, resume, handoff, and on-screen confirmation pass.                                |
| DLV-07 | Finish release hardening before web R1.                                                                    | R1          | Security, performance, accessibility, backup, restore, and failure gates pass.                 |
| DLV-08 | Start Flutter only after React web R1 gates pass.                                                          | Later       | Mobile reuses the released versioned API contracts.                                            |
| DLV-09 | Set usage and cost limits for every paid provider. Estimate delivery only after design and provider tests. | R1          | No unsupported launch date or unbounded paid-provider usage exists.                            |

## 3. Users and Main Flows

### 3.1 User Roles

| **Role**               | **R1 access**                                                                      |
|------------------------|------------------------------------------------------------------------------------|
| Owner                  | Full access to own financial data, settings, exports, backups, and AI history.     |
| Local service operator | Deploys and maintains the service. Has no default right to read financial content. |

### 3.2 Main Flows

| **Flow**             | **Main steps**                                                                                        | **Done when**                                                                                                |
|----------------------|-------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------|
| Add a transaction    | Select account. Enter amount and currency. Classify. Review. Post.                                    | The ledger is balanced and the account balance updates.                                                      |
| Import a file        | Upload CSV or XLSX. Map columns. Preview rows. Fix errors. Commit.                                            | Valid rows post once. The batch has a result report.                                                         |
| Record a transfer    | Select source and target. Enter both amounts and fee.                                                 | Both accounts update. The transfer is not income or expense.                                                 |
| Record a remittance  | Enter sender, receiver, countries, amounts, fee, rate, and status.                                    | Linked cash entries and fees agree with the remittance.                                                      |
| Reconcile an account | Enter statement balance and date. Match items. Explain the difference.                                | The difference is zero or has a clear open item.                                                             |
| Review the month     | Open the dashboard. Select the period and currency. Inspect cash flow.                                | Totals agree with the posted ledger and show the FX basis.                                                   |
| Ask the AI           | Enter a question. Allow read-only retrieval. Review the answer and sources.                           | The answer cites evidence or says that evidence is not enough.                                               |
| Capture with AI      | Type or speak a rough note. Review the transcript. Answer missing-field questions. Confirm the draft. | Only the confirmed draft reaches the FastAPI financial API. A repeated confirmation has no duplicate effect. |
| Start with AI        | Select guided setup. Set currency and time zone. Add one account. Import or add one transaction.      | The user can skip, go back, and edit every choice.                                                           |

## 4. Functional Requirements

### 4.1 Access and User Settings

| **ID** | **Requirement**                                                                                 | **Release** | **Acceptance check**                                                    |
|--------|-------------------------------------------------------------------------------------------------|-------------|-------------------------------------------------------------------------|
| ACC-01 | The system must provide secure sign-in and sign-out.                                            | R1          | Valid credentials create a session. Invalid credentials do not.         |
| ACC-02 | The system must require multi-factor authentication and protected recovery codes for the owner. | R1          | Sign-in requires the configured factors. Recovery revokes old sessions. |
| ACC-03 | The user must be able to revoke all active sessions.                                            | R1          | Revoked sessions fail on the next protected request.                    |
| SET-01 | The user must set a display currency and an IANA time zone.                                     | R1          | Reports and due dates use the saved settings.                           |
| SET-02 | The user must be able to change the display currency without changing source records.           | R1          | Original amounts and currencies stay unchanged.                         |

### 4.2 Accounts and Ledger

| **ID** | **Requirement**                                                                           | **Release** | **Acceptance check**                                           |
|--------|-------------------------------------------------------------------------------------------|-------------|----------------------------------------------------------------|
| LED-01 | The system must support cash, bank, card, wallet, savings, loan, and other account types. | R1          | Each type uses the correct asset or liability sign.            |
| LED-02 | Each account must have a currency, opening balance, opening date, and status.             | R1          | The account list shows these fields.                           |
| LED-03 | Each posted transaction must create balanced journal lines.                               | R1          | The database rejects an unbalanced posting.                    |
| LED-04 | The system must not update or delete a posted financial entry directly.                   | R1          | A correction creates a reversal and a new entry.               |
| LED-05 | The system must link both sides of an account transfer.                                   | R1          | One transfer view shows both journal entries and any fee.      |
| LED-06 | Balance calculations must use opening balances and posted lines.                          | R1          | A rebuilt balance equals the displayed balance.                |
| LED-07 | The user must be able to archive an account with a balance history.                       | R1          | Archived accounts accept no new entries but remain in reports. |
| LED-08 | The user should reconcile an account to a statement balance and date.                     | R1          | The system stores the difference and matched items.            |
| LED-09 | Posting must be atomic and idempotent.                                                    | R1          | A repeated request does not create a duplicate posting.        |

### 4.3 Currencies and Exchange Rates

| **ID** | **Requirement**                                                                                             | **Release** | **Acceptance check**                                               |
|--------|-------------------------------------------------------------------------------------------------------------|-------------|--------------------------------------------------------------------|
| CUR-01 | Each monetary value must have a currency code.                                                              | R1          | No amount can be saved without a currency.                         |
| CUR-02 | The system should use ISO 4217 codes for standard currencies.                                               | R1          | Currency selection uses a controlled list.                         |
| FX-01  | The system must store original amount, original currency, rate, rate date, and rate source. It must compute the display amount from these values. | R1          | A converted transaction shows all six values.                      |
| FX-02  | The rate convention must be explicit and consistent.                                                        | R1          | One unit of source currency times the rate gives display currency. |
| FX-03  | The user must be able to enter or override a rate.                                                          | R1          | The system marks the rate as manual and keeps its history.         |
| FX-04  | The system should get automatic rates from an approved provider.                                            | R1          | Provider, retrieval time, and effective date are stored.           |
| FX-05  | Reports must show when a current or historical rate is missing or stale.                                    | R1          | The affected total is marked incomplete. No rate is invented.      |
| FX-06  | Calculations must use fixed-point decimal values.                                                           | R1          | Tests show no binary floating-point money errors.                  |
| FX-07  | The system must round only at defined display and posting boundaries.                                       | R1          | Rounding rules and residual amounts are traceable.                 |

### 4.4 Daily Transactions

| **ID** | **Requirement**                                                                               | **Release** | **Acceptance check**                                                          |
|--------|-----------------------------------------------------------------------------------------------|-------------|-------------------------------------------------------------------------------|
| TXN-01 | The user must create income, expense, and transfer transactions.                              | R1          | Each type follows the correct ledger rule.                                    |
| TXN-02 | A transaction must store dates, account, amount, currency, category, payee, note, and status. | R1          | Required fields are present before posting.                                   |
| TXN-03 | A transaction should store country, tags, and external reference.                             | R1          | The user can filter by these fields.                                          |
| TXN-04 | The user should split a transaction across categories.                                        | R1          | Split amounts sum to the transaction amount.                                  |
| TXN-05 | The user must search and filter transactions.                                                 | R1          | Filters include date, account, category, currency, country, status, and text. |
| TXN-06 | The system must use pages for large result sets.                                              | R1          | The API does not return an unbounded transaction list.                        |
| TXN-07 | The user should attach receipts or statements.                                                | R1          | Authorized users can preview and download each file.                          |
| TXN-08 | A refund should link to the original expense.                                                 | R1          | A linked refund reduces expense and is not new income.                        |

### 4.5 File Imports

| **ID** | **Requirement**                                                    | **Release** | **Acceptance check**                                        |
|--------|--------------------------------------------------------------------|-------------|-------------------------------------------------------------|
| IMP-01 | R1 must import UTF-8 CSV and XLSX files.                         | R1          | Each supported file reaches the mapping step.               |
| IMP-02 | The user must map columns and preview parsed rows before commit.   | R1          | No financial entry posts during preview.                    |
| IMP-03 | The import must validate dates, amounts, currencies, and accounts. | R1          | Each bad row has a clear error and row number.              |
| IMP-04 | The system must detect possible duplicates.                        | R1          | The user can accept, skip, or review each candidate.        |
| IMP-05 | Each import batch must be atomic or explicitly recoverable.        | R1          | A failed batch leaves no hidden partial postings.           |
| IMP-06 | The user must be able to reverse an import batch.                  | R1          | Reversal removes its effect through traceable entries.      |
| IMP-07 | Large imports should run as background jobs with progress.         | R1          | The page shows queued, running, done, or failed state.      |
| IMP-08 | Direct bank feeds may use the same staging and review rules.       | Later       | Provider rows do not bypass validation or duplicate checks. |
| IMP-09 | Parse XLSX in an isolated worker. Do not execute formulas, macros, or external links. | R1 | Hostile or ambiguous workbook content creates no code execution, network call, or posting. |
| IMP-10 | PDF statements may enter document OCR but are not structured bank imports without a separate confirmed parser. | R1 | OCR text alone cannot commit bank-statement rows. |

### 4.6 Subscriptions and Recurring Items

| **ID** | **Requirement**                                                                                         | **Release** | **Acceptance check**                                              |
|--------|---------------------------------------------------------------------------------------------------------|-------------|-------------------------------------------------------------------|
| SUB-01 | The user must store name, provider, amount, currency, frequency, start date, next due date, and status. | R1          | A subscription can be created and reviewed.                       |
| SUB-02 | The user must be able to pause, resume, end, or cancel a subscription.                                  | R1          | Status and end date control future due items.                     |
| SUB-03 | The recurrence rule must handle month ends and the user time zone.                                      | R1          | Tests cover short months, leap days, and daylight-saving changes. |
| SUB-04 | The user should link a posted payment to a subscription.                                                | R1          | The payment and next due date stay consistent.                    |
| SUB-05 | The system should show upcoming and overdue items.                                                      | R1          | The dashboard and list use the same due rules.                    |
| SUB-06 | The user should record a price change with an effective date.                                           | R1          | History keeps the old amount and the new amount.                  |

### 4.7 Income, Expense, and Budgets

| **ID** | **Requirement**                                                                             | **Release** | **Acceptance check**                                           |
|--------|---------------------------------------------------------------------------------------------|-------------|----------------------------------------------------------------|
| ANA-01 | Reports must separate income, expense, transfer, and financing activity.                    | R1          | Transfers and loan principal do not inflate income or expense. |
| ANA-02 | The user must group income and expense by category, account, currency, country, and period. | R1          | Grouped totals reconcile to the ledger.                        |
| BUD-01 | The user should create a budget by category and period.                                     | R1          | The budget shows planned, actual, and remaining amounts.       |
| BUD-02 | The budget must define its currency and FX basis.                                           | R1          | All compared amounts use the stated basis.                     |
| BUD-03 | The user should set budget alert thresholds.                                                | R1          | Crossing a threshold creates one notification per rule.        |

### 4.8 Savings Goals

| **ID** | **Requirement**                                                                                  | **Release** | **Acceptance check**                                                   |
|--------|--------------------------------------------------------------------------------------------------|-------------|------------------------------------------------------------------------|
| SAV-01 | The user must create a goal with name, target amount, currency, target date, and linked account. | R1          | A goal shows its target and current contributions.                     |
| SAV-02 | The user must link transfers or contributions to a goal.                                         | R1          | The same transfer is not counted twice.                                |
| SAV-03 | The system must show progress and remaining amount.                                              | R1          | Progress uses linked contributions or the selected balance rule.       |
| SAV-04 | The user should record a withdrawal from a goal.                                                 | R1          | Progress decreases without changing the past contribution record.      |
| SAV-05 | The system may forecast the goal completion date.                                                | Later       | The forecast states its assumptions and contribution plan.             |
| SAV-06 | The system should offer emergency-fund and other guided savings templates.                       | R1          | The user sets the target and can edit or remove every suggested value. |

### 4.9 Loans

| **ID** | **Requirement**                                                                                                           | **Release** | **Acceptance check**                                                                                  |
|--------|---------------------------------------------------------------------------------------------------------------------------|-------------|-------------------------------------------------------------------------------------------------------|
| LON-01 | The user must store lender, principal, currency, start date, rate type, rate, term, and payment frequency.                | R1          | The loan record contains all agreed terms.                                                            |
| LON-02 | R1 must support reducing-balance amortized, interest-only, and manual or custom schedules.                                | R1          | Each method has named formulas or editable installments and fixed test cases.                         |
| LON-03 | A calculated schedule is a plan, not financial truth. Each installment must show principal, interest, fees, and due date. | R1          | Actual confirmed entries remain separate from planned installments.                                   |
| LON-04 | An actual payment must link to a loan and a cash account.                                                                 | R1          | Principal reduces debt. Interest and fees post as expense.                                            |
| LON-05 | The user must record rate or term changes with effective dates.                                                           | R1          | The system keeps the old schedule and creates a revised schedule.                                     |
| LON-06 | For an extra payment, ask whether to reduce the term or future installments. Review overpayments.                         | R1          | The user selects the recast method. The balance cannot become negative without a reviewed adjustment. |
| LON-07 | The system may compare payoff scenarios.                                                                                  | Later       | Each scenario states rate, payment, and date assumptions.                                             |
| LON-08 | Store annual rate type, payment frequency, day-count convention, rounding rule, and method parameters.                    | R1          | A calculated schedule can be reproduced from its stored terms.                                        |
| LON-09 | Do not guess missing loan terms. Use a custom schedule or ask for the missing values.                                     | R1          | Incomplete terms create no false calculated schedule.                                                 |
| LON-10 | Support reconciliation between a planned schedule and the lender statement.                                               | R1          | Differences are visible and do not silently change posted entries.                                    |

### 4.10 Cash Remittances

| **ID** | **Requirement**                                                                                         | **Release** | **Acceptance check**                                       |
|--------|---------------------------------------------------------------------------------------------------------|-------------|------------------------------------------------------------|
| REM-01 | The user must store sender, receiver, provider, source country, destination country, and reference.     | R1          | The remittance has a complete route and parties.           |
| REM-02 | The user must store sent amount, sent currency, received amount, received currency, rate, and all fees. | R1          | The review page shows both amounts and the effective rate. |
| REM-03 | The remittance must have initiated, sent, received, cancelled, or failed status.                        | R1          | Every status change has a date and audit event.            |
| REM-04 | The user must link source and destination account entries.                                              | R1          | The principal is not counted as income or expense.         |
| REM-05 | Fees must post as separate expense lines.                                                               | R1          | Fee totals agree with the remittance record.               |
| REM-06 | The user should attach a receipt or proof.                                                              | R1          | The file is linked and access controlled.                  |
| REM-07 | A cancelled or returned remittance must use reversal entries.                                           | R1          | The original record stays traceable.                       |

### 4.11 Dashboard and Reports

| **ID** | **Requirement**                                                                   | **Release** | **Acceptance check**                                               |
|--------|-----------------------------------------------------------------------------------|-------------|--------------------------------------------------------------------|
| DSH-01 | The dashboard must show total balance, assets, liabilities, and net worth.        | R1          | Each total links to its account breakdown.                         |
| DSH-02 | The dashboard must show income, expense, and net cash flow for a selected period. | R1          | The totals exclude transfers as defined in Section 6.              |
| DSH-03 | The dashboard must show savings progress and loan balances.                       | R1          | Each figure links to the source goal or loan.                      |
| DSH-04 | The dashboard must show upcoming subscriptions and recent remittances.            | R1          | Due dates and statuses match their source records.                 |
| DSH-05 | The user must filter by date, account, category, currency, and country.           | R1          | All visible widgets use the same filter state.                     |
| DSH-06 | Each converted total must show display currency and rate freshness.               | R1          | Missing rates produce a clear incomplete state.                    |
| RPT-01 | The system should keep net worth history.                                         | R1          | A historical point can be rebuilt from entries and dated rates.    |
| RPT-02 | The user must export filtered transactions and summary reports.                   | R1          | CSV export preserves source values and uses safe formula escaping. |
| RPT-03 | The system should provide a monthly cash-flow report.                             | R1          | The report reconciles opening and closing cash balances.           |

### 4.12 AI Assistant and RAG

| **ID** | **Requirement**                                                                    | **Release** | **Acceptance check**                                                                                |
|--------|------------------------------------------------------------------------------------|-------------|-----------------------------------------------------------------------------------------------------|
| AI-01  | The user must ask questions in natural language.                                   | R1          | The assistant accepts a question and returns an answer or a clear failure.                          |
| AI-02  | The assistant must use only authorized user data and approved reference documents. | R1          | Access tests return no data outside the user scope.                                                 |
| AI-03  | The assistant must use deterministic tools for totals and other calculations.      | R1          | Numeric answers cite a tool result, not model arithmetic.                                           |
| AI-04  | The assistant must cite source records or document passages.                       | R1          | The user can open each cited source.                                                                |
| AI-05  | The assistant must say when evidence is not enough.                                | R1          | Evaluation cases contain no invented value or source.                                               |
| AI-06  | The assistant must create drafts only. It must never post directly.                | R1          | No financial change occurs without explicit user confirmation and FastAPI financial API validation. |
| AI-07  | The user must be able to clear conversation history.                               | R1          | Messages and related retrieval data are removed under the deletion policy.                          |
| AI-08  | The assistant should show filters, date ranges, currencies, and FX basis used.     | R1          | The answer states its reporting scope.                                                              |
| AI-09  | The user should rate an answer and report an error.                                | R1          | Feedback links to the answer without exposing private content in logs.                              |
| AI-10  | The AI service must use LangChain for RAG orchestration and model adapters.        | R1          | Chains and tools stay behind the AI module interface.                                               |
| AI-11  | The AI service must send redacted traces to Langfuse.                              | R1          | A test trace links model, tool, and retrieval steps without restricted content.                     |
| AI-12  | Langfuse failure must not block core financial operations.                         | R1          | Fault injection shows that posting continues and AI fails safely.                                   |

### 4.13 Notifications

| **ID** | **Requirement**                                                               | **Release** | **Acceptance check**                                                              |
|--------|-------------------------------------------------------------------------------|-------------|-----------------------------------------------------------------------------------|
| NOT-01 | The system should notify the user about due subscriptions and loan payments.  | R1          | Each due rule creates one notification per event.                                 |
| NOT-02 | The system must report import, export, and AI job failures.                   | R1          | The message gives a safe error summary and next action.                           |
| NOT-03 | The user must control notification channels and schedules.                    | R1          | Disabled channels receive no routine message.                                     |
| NOT-04 | The system must notify the user about new sessions and security changes.      | R1          | Security notices cannot be disabled through routine preferences.                  |
| NOT-05 | The user must be able to group routine notices into a daily or weekly digest. | R1          | Digest mode groups eligible notices without duplicating them.                     |
| NOT-06 | The user must be able to set quiet hours and notice priority.                 | R1          | Routine notices respect quiet hours. Security notices follow the security policy. |
| NOT-07 | Support browser Web Push through a service worker after explicit permission. | R1 | A granted browser subscription receives approved event classes. Denial leaves in-app notices available. |
| NOT-08 | Support operating-system push in the Flutter applications. | Later | Mobile permission, token registration, revocation, and deep-link tests pass. |
| NOT-09 | Keep push payloads generic. Exclude balances, amounts, account names, documents, and other sensitive values. | R1 | Payload inspection finds only an event class and safe opaque reference. |
| NOT-10 | Store push subscriptions and device tokens per device and revoke them on logout or removal. | R1 | A revoked endpoint receives no further private account event. |
| NOT-11 | A notification action may open an authenticated view but must not confirm, post, reverse, or delete financial records. | R1 | Notification actions alone create no financial effect. |

### 4.14 Data Portability, Audit, and Privacy Controls

| **ID** | **Requirement**                                                                                               | **Release** | **Acceptance check**                                                                      |
|--------|---------------------------------------------------------------------------------------------------------------|-------------|-------------------------------------------------------------------------------------------|
| DAT-01 | The user must export all core financial data in a documented machine-readable format.                         | R1          | The export includes related identifiers and currency metadata.                            |
| DAT-02 | The system must support encrypted coordinated PostgreSQL and SeaweedFS backups and tested clean-host restore. | R1          | A restore test verifies both recovery boundaries and meets the approved recovery targets. |
| DAT-03 | The user must request account and data deletion.                                                              | R1          | Deletion covers source data, files, indexes, and embeddings, subject to law.              |
| DAT-04 | The system must apply documented retention rules.                                                             | R1          | Expired data is removed or anonymized by an audited job.                                  |
| AUD-01 | The system must audit sign-in, posting, reversal, import, export, deletion, and access changes.               | R1          | Each event has actor, time, action, object, and result.                                   |
| AUD-02 | Audit records must be append-only for normal application roles.                                               | R1          | The application role cannot rewrite an audit event.                                       |

### 4.15 Today View and Review Inbox

The Today view must turn financial data into a short action list. It must show data freshness and direct the user to the next safe action.

| **ID** | **Requirement**                                                                                                                 | **Release** | **Acceptance check**                                                                                 |
|--------|---------------------------------------------------------------------------------------------------------------------------------|-------------|------------------------------------------------------------------------------------------------------|
| DAY-01 | The Today view must show due items, uncategorized entries, duplicates, missing rates, failed jobs, and reconciliation warnings. | R1          | Each visible item links to its cause and next action.                                                |
| DAY-02 | The Today view must show the last balance update and data freshness.                                                            | R1          | Outdated information is marked and cannot appear as current.                                         |
| DAY-03 | The user must be able to act on each attention item without searching through modules.                                          | R1          | Each item has a working review, update, dismiss, or resolve action.                                  |
| DAY-04 | The review inbox must support single and bulk review.                                                                           | R1          | Bulk review applies only to selected rows and reports every result.                                  |
| DAY-05 | The user must be able to create, edit, disable, and audit category rules.                                                       | R1          | A rule changes future suggestions or approved imports only under its stated mode.                    |
| DAY-06 | The app may suggest categories but must not silently change confirmed categories.                                               | R1          | Suggestions need confirmation unless a user-created rule explicitly allows automatic classification. |

### 4.16 AI-Guided Setup and Quick Capture

The AI must accept incomplete text or voice input. It must collect required fields through short questions. Every financial action must use a structured draft and explicit confirmation.

| **ID** | **Requirement**                                                                                             | **Release** | **Acceptance check**                                                                      |
|--------|-------------------------------------------------------------------------------------------------------------|-------------|-------------------------------------------------------------------------------------------|
| ONB-01 | AI-guided setup must help with display currency, time zone, first account, and first import or transaction. | R1          | A new user reaches a useful dashboard without reading external documentation.             |
| ONB-02 | The user must be able to skip, go back, and edit guided setup choices.                                      | R1          | No setup step traps the user or creates an unconfirmed financial entry.                   |
| CAP-01 | The user must be able to type a rough transaction or financial note.                                        | R1          | The AI creates a draft with known fields and marks missing fields.                        |
| CAP-02 | The user must be able to use turn-based and interruptible live voice with a spoken or text reply.           | R1          | WebRTC interruption, reconnect, transcript correction, and text fallback pass.            |
| CAP-03 | The AI must ask only for fields required to complete the selected action.                                   | R1          | Ambiguous amount, currency, account, date, or action type is not guessed.                 |
| CAP-04 | The draft preview must show the action type, amount, currency, account, date, category, and source input.   | R1          | The user can edit every field before confirmation.                                        |
| CAP-05 | Every financial write must require explicit user confirmation.                                              | R1          | Closing the chat, speaking without confirmation, or a model tool call creates no posting. |
| CAP-06 | The FastAPI financial API must validate and post the confirmed draft with an idempotency key.               | R1          | Repeated confirmation returns the original result and creates no duplicate.               |
| CAP-07 | The system must warn about a possible duplicate before confirmation.                                        | R1          | The user can cancel or confirm after reviewing the candidate.                             |
| CAP-08 | A confirmed AI-created posting must use the same correction and reversal rules as manual entry.             | R1          | The AI cannot directly delete or rewrite the posted entry.                                |

### 4.17 Recurring Income, Bills, and Planned Cash

Recurring features must cover income and normal household bills, not only subscriptions. Forward guidance must show its inputs and limits.

| **ID** | **Requirement**                                                                                                             | **Release** | **Acceptance check**                                                      |
|--------|-----------------------------------------------------------------------------------------------------------------------------|-------------|---------------------------------------------------------------------------|
| BIL-01 | The user must record recurring salary, irregular expected income, rent, utilities, insurance, school fees, and other bills. | R1          | Each item supports fixed or variable amounts and a due rule.              |
| BIL-02 | The cash calendar must show expected income, bills, subscriptions, and loan payments.                                       | R1          | Each item links to its recurrence rule and status.                        |
| BIL-03 | The user must be able to match actual income or a payment to an expected item.                                              | R1          | A matched item cannot be counted again as another expected payment.       |
| BIL-04 | Planned cash left must use selected cash, confirmed expected income, and known commitments.                                 | R1          | The view shows included accounts, items, dates, and the calculation time. |
| BIL-05 | The app must not claim that a purchase is affordable when current data is missing or stale.                                 | R1          | The app shows the missing inputs and gives no false approval.             |
| BIL-06 | Every dashboard and planned-cash figure must open its source explanation.                                                   | R1          | The explanation shows source records, filters, currency, and FX basis.    |

### 4.18 Receipt Capture

| **ID** | **Requirement**                                                           | **Release** | **Acceptance check**                                                  |
|--------|---------------------------------------------------------------------------|-------------|-----------------------------------------------------------------------|
| REC-01 | The web app must accept receipt photos and supported document files.      | R1          | The upload follows file security controls and shows progress.         |
| REC-02 | OCR may suggest merchant, date, amount, currency, and tax or fee fields.  | R1          | The user reviews every suggested value before it enters a draft.      |
| REC-03 | The user must be able to link a receipt to a new or existing transaction. | R1          | The link does not create a duplicate transaction.                     |
| REC-04 | OCR or speech failure must leave a usable manual-entry path.              | R1          | The uploaded file remains available and no draft posts automatically. |
| REC-05 | Accept PDF, TXT, JPEG, PNG, and SVG document inputs under the common file-security controls. | R1 | Every accepted type follows quarantine, validation, active, and deletion states. |
| REC-06 | Decode TXT directly. Extract PDF text before OCR. OCR JPEG and PNG. Sanitize and rasterize SVG in isolation before OCR. | R1 | Each type follows the correct route. SVG scripts and external resources do not execute. |
| REC-07 | Use a locally deployed PaddleOCR-VL 0.9B model as the OCR baseline. Pin the exact release after evaluation. | R1 | The approved model version and configuration appear in the processing record. |
| REC-08 | OCR output must retain document version, page or image region, model version, and processing status. | R1 | Extracted values link to their source evidence and remain editable drafts. |

## 5. Suggested Additional Features

These features extend the requested scope. The R1 items below are included in this draft because they improve trust, control, or daily use. Later items need separate approval.

| **Feature**                      | **Value**                                                                                                     | **Proposed release** |
|----------------------------------|---------------------------------------------------------------------------------------------------------------|----------------------|
| Account reconciliation           | Finds missing or duplicate entries before reports are trusted.                                                | R1                   |
| Budgets and budget alerts        | Turns transaction history into a spending plan.                                                               | R1                   |
| Net worth history                | Shows asset and debt change over time.                                                                        | R1                   |
| Receipts and statements          | Keeps evidence next to each financial record.                                                                 | R1                   |
| Full export, backup, and restore | Reduces lock-in and data-loss risk.                                                                           | R1                   |
| Audit history and reversals      | Makes corrections clear and prevents silent changes.                                                          | R1                   |
| Duplicate import review          | Prevents repeated files from inflating activity.                                                              | R1                   |
| Cash-flow calendar               | Shows expected income, bills, subscriptions, and debt payments by date.                                       | R1                   |
| Planned cash left                | Shows selected cash plus confirmed income minus known commitments, with assumptions.                          | R1                   |
| Debt payoff scenarios            | Compares extra payments and time to repay.                                                                    | Later                |
| FX rate alerts                   | Tells the user when a watched rate crosses a limit.                                                           | Later                |
| Anomaly detection                | Flags unusual amounts or possible duplicate subscriptions for review.                                         | Later                |
| Tax-category export              | Prepares categorized records for a tax professional. It does not file tax.                                    | Later                |
| Today action list                | Groups due items, review work, failed jobs, and data-quality warnings.                                        | R1                   |
| AI-guided setup and capture      | Reduces setup and entry effort through text, turn-based voice, and live voice.                                | R1                   |
| Advanced cash-flow forecast      | Adds scenarios and longer projections after the basic cash calendar is trusted.                               | Later                |
| Full-duplex voice                | Adds interruptible real-time conversation with WebRTC, transcript correction, safe resume, and text fallback. | R1                   |

> *Suggested features must not change financial meaning. Each report and forecast must show its inputs and assumptions.*

## 6. Business Rules and Calculations

### 6.1 Money and Currency Rules

| **Rule ID** | **Rule**                                                                                                                                                      |
|-------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------|
| BR-01       | Use fixed-point decimal storage and arithmetic. Never use binary floating point for money.                                                                    |
| BR-02       | Keep the original amount and currency. Store converted values as separate values.                                                                             |
| BR-03       | Define the rate as display-currency units for one unit of source currency.                                                                                    |
| BR-04       | Use full stored precision in calculations. Round for display by the currency rule.                                                                            |
| BR-05       | A missing rate must produce an incomplete state. Do not use zero or a guessed rate.                                                                           |
| BR-06       | A manual rate override must keep author, time, source, and reason.                                                                                            |
| BR-07       | Store event time in UTC. Store the local financial date and user time zone with the event.                                                                    |
| BR-08       | Transport money as decimal strings in JSON. Never use a JSON floating-point number for money.                                                                 |
| BR-09       | Each posting must have one fixed ledger currency. A display-currency change must not change a posting or journal line.                                        |
| BR-10       | Each journal line must store account-currency and ledger-currency values. Keep original amount, original currency, and FX metadata when conversion is needed. |
| BR-11       | A reversal must reuse the original account values, ledger values, and FX metadata. Do not use a new market rate.                                              |
| BR-12       | A cross-currency difference or rounding residual must use an explicit visible journal line. Do not hide it in a total.                                        |

### 6.2 Financial Meaning

| **Event**              | **Required treatment**                                                      |
|------------------------|-----------------------------------------------------------------------------|
| Account transfer       | Not income or expense. A fee is expense.                                    |
| Credit card charge     | Expense at charge time. The card liability increases.                       |
| Credit card payment    | Transfer between cash and card liability. Not a second expense.             |
| Savings contribution   | Transfer or goal allocation. Not expense.                                   |
| Loan disbursement      | Cash asset and loan liability increase. It is not income.                   |
| Loan principal payment | Cash and loan liability decrease. It is not expense.                        |
| Loan interest or fee   | Expense in the correct period.                                              |
| Linked refund          | Reduces the related expense. It is not new income.                          |
| Remittance principal   | Transfer or receivable movement until receipt. It is not expense or income. |
| Remittance fee         | Expense. Keep each fee component visible.                                   |

### 6.3 Report Definitions

| **Measure**          | **Definition and basis**                                                                               |
|----------------------|--------------------------------------------------------------------------------------------------------|
| Net cash flow        | Income minus expense for the selected period. Exclude transfers and financing principal.               |
| Current net worth    | Current asset balances minus current liability balances in the display currency.                       |
| Historical net worth | Asset minus liability at each historical date, using the stated dated FX basis.                        |
| Income and expense   | Use posted transaction-date entries. State whether reports use transaction FX or report-date FX.       |
| Account balance      | Opening balance plus posted journal lines up to the selected date and status.                          |
| Savings progress     | Selected contribution basis divided by target. Show the basis. Cap only the visual bar, not the value. |
| Loan balance         | Remaining principal from posted loan entries. Show interest and fees apart.                            |

### 6.4 Ledger Invariants

- Ledger-currency debits must equal ledger-currency credits. Enforce this rule in PostgreSQL through a posting function or deferred constraint trigger.

- Each journal line must belong to one account and one posting. Debit and credit values cannot be negative. A line has a debit or a credit, not both.

- A posting, its lines, idempotency result, audit event, required durable job, and outbox event must commit in one database transaction.

- Scope an idempotency key to owner and operation and store a request hash. The same key and request return the original result. The same key with a different request fails.

- A reversal must link to the original posting and reuse its stored values and FX metadata. Posted records use reversals, not direct update or deletion.

- A report total must be reproducible from source lines and stored FX metadata.

- No AI service or background worker may post directly. A repeated source item must not create a second financial effect.

### 6.5 Multi-Currency Journal Model

The journal is the financial source of truth. Reports and cached balances must reproduce its values. The display currency is a view setting only.

| **ID** | **Requirement**                                                                                               | **Release** | **Acceptance check**                                                                              |
|--------|---------------------------------------------------------------------------------------------------------------|-------------|---------------------------------------------------------------------------------------------------|
| JRN-01 | Each posting must have a fixed ledger currency independent of the user display currency.                      | R1          | Changing display currency leaves posting and journal-line values unchanged.                       |
| JRN-02 | Each line must store account-currency debit or credit and ledger-currency debit or credit.                    | R1          | A mixed-currency posting preserves both sets of values and their currency codes.                  |
| JRN-03 | A line must retain original amount, original currency, and FX metadata when conversion is required.           | R1          | The stored evidence identifies rate, effective date, source, and conversion convention.           |
| JRN-04 | Debit and credit values must be non-negative. A line must contain one side only.                              | R1          | Negative values, both sides, and neither side fail database validation.                           |
| JRN-05 | Ledger-currency debits must equal ledger-currency credits before a posting becomes final.                     | R1          | A direct unbalanced insert fails at the database boundary, not only in API validation.            |
| JRN-06 | Opening balances must use opening postings.                                                                   | R1          | An opening balance rebuilds from journal lines and has no separate hidden balance write.          |
| JRN-07 | Posted records must use linked reversals. Direct update or deletion is forbidden.                             | R1          | A reversal preserves the original record and restores its financial effect.                       |
| JRN-08 | A reversal must use original account values, ledger values, and FX metadata.                                  | R1          | A changed market rate does not change the reversal values.                                        |
| JRN-09 | Cross-currency differences and rounding residuals must have explicit visible lines.                           | R1          | A residual has a named account or category and reconciles in the ledger currency.                 |
| JRN-10 | Cached balances must be rebuildable and verified against journal lines.                                       | R1          | A verification job detects and repairs or reports every difference without changing source lines. |
| JRN-11 | Idempotency must be scoped to owner and operation and include a canonical request hash.                       | R1          | Same key and request return one result. Same key and changed request fail.                        |
| JRN-12 | Posting, lines, idempotency result, audit event, required durable job, and outbox event must commit together. | R1          | Fault injection cannot leave a committed posting without its required durable records.            |

### 6.6 Country and Currency Scope

R1 uses a country-neutral product model. Exact deployment and provider regions remain operational decisions.

| **ID** | **Requirement**                                                                            | **Release** | **Acceptance check**                                                                               |
|--------|--------------------------------------------------------------------------------------------|-------------|----------------------------------------------------------------------------------------------------|
| GEO-01 | Use standard ISO 3166 country codes for country fields. Do not fix R1 to one country list. | R1          | Accounts, transactions, and remittances store valid country codes without a hardcoded market list. |
| GEO-02 | Use ISO 4217 currency codes and let the user enable the currencies they need.              | R1          | A user can enable a supported standard currency without a code change.                             |
| GEO-03 | Ask for the primary display currency during setup. Do not guess a default.                 | R1          | Setup cannot finish with an unstated display currency. The user makes an explicit choice.          |
| GEO-04 | Allow the display currency to change under the existing FX and journal rules.              | R1          | No posting, journal line, original amount, or FX evidence changes.                                 |
| GEO-05 | Support manual FX. An automatic FX provider is optional and is not an R1 posting blocker.  | R1          | Cross-currency entry works with a valid manual rate. Same-currency entry needs no provider.        |
| GEO-06 | Do not add country-specific tax, bank-feed, or compliance claims to R1.                    | R1          | The product makes no localized claim that has not been reviewed and implemented.                   |
| GEO-07 | Record the actual deployment, provider, and backup regions before activating each service. | R1          | The provider registry and recovery record state the real regions. No region is guessed.            |
| GEO-08 | Use Frankfurter MCP at https://mcp.frankfurter.dev/ for optional automatic reference rates. Use get_rates, not convert, as the application rate source. | R1 | The adapter stores base, quote, rate, effective date, selected provider or dataset, and retrieval time. |
| GEO-09 | Treat Frankfurter rates as reference rates, not guaranteed execution rates. Preserve manual overrides and reuse stored FX evidence for reversals. | R1 | An override keeps author and reason. A reversal never requests a new market rate. |
| GEO-10 | Restrict automatic currency selection to user-enabled ISO 4217 currencies. Other assets exposed by the service are outside R1. | R1 | Unsupported asset codes cannot enter the currency configuration. |

## 7. Data Requirements

### 7.1 Core Data Groups

| **Group**     | **Main records**                                                                                            | **Key rule**                                                               |
|---------------|-------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------|
| Identity      | User, credential reference, session, factor, preference                                                     | Every owned record has a user scope.                                       |
| Accounts      | Account, account type, opening balance, reconciliation                                                      | Currency and sign are explicit.                                            |
| Ledger        | Posting, journal line, category, tag, payee, reversal                                                       | Balanced. Money values are append-only after posting. Category, payee, tag, and note are versioned labels.                                    |
| Currency      | Currency, FX rate, rate source, rate override                                                               | Rate date and convention are required.                                     |
| Transfers     | Transfer link, fee link, source and target postings                                                         | Two sides cannot diverge.                                                  |
| Imports       | Batch, source file, raw row, mapping, error, duplicate decision                                             | Raw input is traceable.                                                    |
| Subscriptions | Rule, schedule, price history, payment link                                                                 | Dates use the user time zone.                                              |
| Budgets       | Budget, period, category limit, alert threshold                                                             | Currency and FX basis are explicit.                                        |
| Savings       | Goal, contribution link, withdrawal link                                                                    | A link is unique per goal and posting.                                     |
| Loans         | Loan, term change, schedule, installment, payment link                                                      | Principal and interest stay separate.                                      |
| Remittances   | Remittance, party, fee, status event, entry link, proof                                                     | Both currency legs stay linked.                                            |
| Documents     | Document, version, object key, checksum, storage state, index state, extracted text, chunk                  | SeaweedFS stores bytes. PostgreSQL stores metadata and processing state.   |
| AI            | Conversation, message, graph checkpoint, tool result, citation, feedback, chunk, embedding                  | Retrieval and checkpoints keep owner, document, index, and model versions. |
| Operations    | Notification, audit event, durable job, schedule, logical occurrence, outbox event, idempotency key, export | PostgreSQL owns durable state. Redis is never financial truth.             |

### 7.2 Data Quality Rules

- Use database constraints for ownership, required values, valid states, and unique source references.

- Use foreign keys for record links. Define delete behavior for every relation.

- Keep raw import rows and their checksum for duplicate control.

- Use optimistic locking or a version field for editable records.

- Use soft deletion only where recovery or audit needs it. Do not use it to bypass erasure duties.

- Rebuild account balances and materialized totals in verification jobs.

- Keep schema migrations forward-only after release. Use a tested recovery path for failed deployment.

### 7.3 Data Classification

| **Class**  | **Examples**                                                | **Required handling**                                             |
|------------|-------------------------------------------------------------|-------------------------------------------------------------------|
| Restricted | Credentials, session tokens, MFA secrets, private keys      | Never log. Encrypt and restrict to the service that needs them.   |
| Sensitive  | Transactions, balances, loan terms, documents, AI messages  | Encrypt in transit and at rest. Apply owner checks and redaction. |
| Internal   | Job state, performance metrics, non-sensitive configuration | Limit to operations and engineering roles.                        |
| Public     | Product help and public interface assets                    | No private user content.                                          |

### 7.4 Object Storage and Index Lifecycle

SeaweedFS stores bytes. PostgreSQL stores document metadata, state, extracted text, chunks, and embeddings. OCR or index failure must not make an original file unavailable.

| **ID** | **Requirement**                                                                                                                                | **Release** | **Acceptance check**                                                                        |
|--------|------------------------------------------------------------------------------------------------------------------------------------------------|-------------|---------------------------------------------------------------------------------------------|
| OBJ-01 | Use server-generated object keys. Keep the original filename only as metadata.                                                                 | R1          | A hostile or duplicate filename cannot select an object key or overwrite another file.      |
| OBJ-02 | Use quarantine/{document_id}/{version_id}, active/{document_id}/{version_id}, and exports/{export_id} key forms.                               | R1          | Objects appear in the correct lifecycle area without owner input in the key.                |
| OBJ-03 | Storage states must include uploading, quarantined, validating, active, delete_pending, deleted, and failed.                                   | R1          | Every transition is validated and audited. A failed upload cannot appear active.            |
| OBJ-04 | Index states must include not_required, pending, processing, ready, and failed.                                                                | R1          | Index failure leaves an active original available for authorized download.                  |
| OBJ-05 | Check file signature, media type, checksum, malware status, processing limits, and available disk before activation.                           | R1          | A mismatch or unsafe object stays unavailable to normal retrieval and preview.              |
| OBJ-06 | Limit receipt or photo files to 10 MB, PDF or statement files to 25 MB, and CSV or XLSX files to 50 MB or 100,000 rows, whichever comes first.               | R1          | Proxy, FastAPI, and worker tests reject excess data at each layer. Limits are configurable. |
| OBJ-07 | Only active document and index versions may be searchable.                                                                                     | R1          | An old, deleted, replaced, or processing version returns no search result.                  |
| OBJ-08 | Reindexing must build and validate a new index version before activation.                                                                      | R1          | The old version serves until the new version passes validation, then old data is retired.   |
| OBJ-09 | Reconciliation must detect stale uploads, orphan objects, missing objects, checksum corruption, old quarantine objects, and repeated indexing. | R1          | Fault fixtures create each condition and the job reports or repairs it safely.              |
| OBJ-10 | Deletion must first exclude a source from retrieval, then remove chunks and embeddings, then delete objects idempotently.                      | R1          | A retry creates no error or resurrection. Past citations say the source is unavailable.     |
| OBJ-11 | Downloads require owner authorization and FastAPI streaming or a short-lived signed URL.                                                       | R1          | Buckets are private. Expired, cross-owner, and unsigned access fails.                       |
| OBJ-12 | Live voice must stream without a permanent audio file by default.                                                                              | R1          | No raw recording appears in SeaweedFS unless a separate approved option enables it.         |

### 7.5 Retention and Secure Deletion

These are the approved R1 defaults. Backup rotation uses 7 daily, 4 weekly, and 6 monthly copies. Legal exceptions and the exact backup service and region remain open. A deletion claim must match actual off-site expiry.

| **ID** | **Requirement**                                                                                              | **Release** | **Acceptance check**                                                             |
|--------|--------------------------------------------------------------------------------------------------------------|-------------|----------------------------------------------------------------------------------|
| RET-01 | Keep posted financial records and financial audit events until the owner requests deletion.                  | R1          | Normal retention jobs do not remove posted history or its audit events.          |
| RET-02 | Keep original receipts and statements until the owner requests deletion.                                     | R1          | Document deletion follows the lifecycle and removes active retrieval data first. |
| RET-03 | Keep AI history until owner deletion or the selected automatic deletion period.                              | R1          | The selected period removes messages and related private retrieval copies.       |
| RET-04 | Delete failed temporary uploads after 7 days.                                                                | R1          | A retention job removes expired quarantine objects and records the result.       |
| RET-05 | Retain redacted local Langfuse traces and normal application logs for 30 days.                               | R1          | Expiry jobs remove eligible records without removing financial history.          |
| RET-06 | Retain security logs for 90 days.                                                                            | R1          | Security retention is separate from normal application log retention.            |
| RET-07 | Do not claim immediate deletion from backups. State the actual backup expiry and off-site deletion behavior. | R1          | The user-facing deletion result names any backup retention limit.                |

## 8. Architecture and Engineering Requirements

### 8.1 Confirmed Technology Stack

| **Item**                | **Definition**                                                                                       |
|-------------------------|------------------------------------------------------------------------------------------------------|
| Frontend                | React, TypeScript, TanStack Query, Zustand, React Hook Form, Zod, and URL state.                     |
| Core backend            | FastAPI with Python. It is the only financial write path.                                            |
| AI service              | Python, LangChain, LangGraph, local generation and embedding adapters, and a local-first voice adapter.                                                 |
| AI observability        | Local self-hosted Langfuse with redacted traces and evaluation records.                              |
| Primary database        | PostgreSQL for financial data, metadata, durable jobs, checkpoints, audit, and outbox state.         |
| Keyword retrieval       | PostgreSQL Full-Text Search with a tsvector and GIN index.                                           |
| Semantic retrieval      | pgvector in PostgreSQL with an HNSW index.                                                           |
| Hybrid retrieval        | Reciprocal Rank Fusion combines keyword and vector ranks. Raw scores are not compared.               |
| Object storage          | SeaweedFS for original documents and exports. Buckets are private.                                   |
| Task broker and results | Redis for Celery messages and short-lived results. It is not durable financial truth.                |
| Background work         | Celery workers, a PostgreSQL outbox dispatcher, and exactly one normal Celery Beat process.          |
| Real-time transport     | SSE for text AI events. WebRTC for live audio. DataChannel for control where supported.              |
| Deployment              | Docker Compose. Phase 1 on the owner's laptop. Phase 2 on a home server through a private VPN.                                          |
| OCR                     | Local PaddleOCR-VL 0.9B family. The exact release is pinned after evaluation.                      |
| Automatic FX            | Frankfurter MCP for optional reference rates. Manual FX remains available.                          |
| Notifications           | In-app notification centre, browser Web Push, and mobile operating-system push.                     |
| Mobile applications     | Flutter for iOS and Android after the React web release.                                             |
| Open components         | Exact local generation and embedding models, local voice stack, optional cloud host, and off-site backup service remain open. |

### 8.2 Proposed Architecture

Use a modular finance API and a separate Python AI and worker service. Deploy the web client, FastAPI financial API, Python dispatcher, Celery workers, Redis, and Langfuse. Keep one PostgreSQL cluster for relational, outbox, and vector data. Use SeaweedFS for original files and exports.

| **Layer**                   | **Responsibility**                                                                               | **Engineering rule**                                                                       |
|-----------------------------|--------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------|
| React client                | Pages, forms, dashboard, AI chat, live voice, accessibility                                      | TanStack Query owns server data. Zustand owns temporary UI and real-time state.            |
| FastAPI financial API       | Authorization, financial commands, queries, uploads, downloads, confirmations, OpenAPI           | Only financial write path. Commits posting, audit, idempotency, jobs, and outbox together. |
| Python AI service           | LangChain adapters, LangGraph runs, retrieval, read-only tools, drafts, model and voice gateways | No arbitrary SQL, direct posting, or long-lived provider secret in the browser.            |
| Python dispatcher           | Claims outbox rows and publishes Celery messages                                                 | Uses row locks, dispatch leases, bounded retry, and safe replay.                           |
| Celery workers              | Imports, documents, notifications, maintenance, parsing, OCR, embeddings, exports                | Idempotent tasks. Interactive AI and live voice never wait for Celery.                     |
| Celery Beat                 | Triggers schedule scans                                                                          | One normal Beat process. PostgreSQL owns schedules and logical occurrences.                |
| Redis                       | Celery broker, short-lived results, and approved ephemeral entries                               | Loss cannot remove committed financial data or a required durable job.                     |
| PostgreSQL                  | Transactions, constraints, reporting, metadata, schedules, audit, jobs, outbox, checkpoints      | Enforces ledger balance and owner scope. Runtime roles are not superusers.                 |
| PostgreSQL FTS and pgvector | Keyword and semantic candidate retrieval                                                         | Only active owner-scoped document and index versions are searchable.                       |
| SeaweedFS                   | Original files, quarantined uploads, active objects, and exports                                 | PostgreSQL controls metadata and state. Reconciliation compares both stores.               |
| Local Langfuse              | Redacted AI traces, evaluations, feedback, latency, tokens, and cost                             | Runs in Compose. Failure does not block core finance.                                      |
| Voice stack adapter         | Realtime speech session through an approved local-first voice stack                            | Keep model credentials on the server. Exact local stack remains open.                       |

### 8.3 Backend Module Boundaries

| **Module**              | **Owns**                                         | **Must not own**                       |
|-------------------------|--------------------------------------------------|----------------------------------------|
| Identity and access     | Sessions, factors, authorization policy          | Financial calculations                 |
| Ledger                  | Postings, lines, transfers, balances, reversals  | AI generation                          |
| Currency                | Currencies, rates, conversion, rounding          | Account UI                             |
| Imports                 | Staging, mapping, validation, duplicate review   | Direct provider posting                |
| Planning                | Subscriptions, budgets, goals, schedules         | Authentication                         |
| Debt and remittance     | Loans, schedules, remittance state and links     | Unreviewed automatic payments          |
| Reporting               | Deterministic aggregates and exports             | Language-model arithmetic              |
| Documents and AI        | Parsing, chunks, retrieval, tools, conversations | Unrestricted SQL or transaction writes |
| Notifications and audit | Delivery, preferences, security and audit events | Source financial truth                 |

### 8.4 Engineering Rules

- Keep TypeScript strict mode on in the React client. Use typed Python interfaces and validation in FastAPI and AI modules.

- Share API types through generated contracts. Do not share database entities as public API types.

- Validate all input at the trust boundary.

- Use explicit transaction boundaries for posting and reversal commands.

- Use database connection pooling and bounded query time.

- Use cursor pages for large lists. Set a maximum page size.

- Write each financial change and its outbox event in one PostgreSQL transaction.

- Keep provider adapters behind small interfaces. Test provider failures.

- The Python dispatcher must create Celery messages. FastAPI writes durable outbox records and does not construct Celery protocol messages.

- Interactive AI uses SSE for text events and WebRTC for live audio. LangGraph processes finalized events, not audio packets.

- Use LangGraph for explicit input, clarification, preview, confirmation, submission, and result states. Save resumable checkpoints with owner and version scope.

- The model must produce a schema-validated draft. Only the FastAPI financial API may turn a confirmed draft into a posting.

- Celery workers must not post financial entries directly. Return staging results to the FastAPI ledger command.

- Pin LangChain, LangGraph, and Langfuse versions. Run graph, tool, retrieval, and trace contract tests before each upgrade.

- Record architecture decisions for ledger, FX, AI access, storage, and deployment.

- Do not split modules into services without measured scale or isolation needs.

### 8.5 Database and Vector Store Decision

Select PostgreSQL for financial records and pgvector for R1 retrieval. This choice protects ledger correctness and keeps relational and vector metadata under one transaction model. PostgreSQL and SeaweedFS are separate recovery boundaries. Their backups need coordination.

| **Option**             | **Decision**           | **Reason**                                                                                                |
|------------------------|------------------------|-----------------------------------------------------------------------------------------------------------|
| PostgreSQL             | Selected for R1        | ACID posting, fixed-point values, constraints, reporting, and coordinated recovery with object inventory. |
| MySQL                  | Not selected           | No proven gain for this product. It loses the simple pgvector path.                                       |
| MongoDB                | Not selected           | Flexible documents do not justify a second ledger model or weaker fit for financial constraints.          |
| Distributed SQL        | Later only if required | Use only after a stated multi-region or scale need. The need is unknown.                                  |
| pgvector               | Selected for R1        | Metadata and vectors share owner filters, deletion, backup, and recovery.                                 |
| Dedicated vector store | Not selected for R1    | Add only for a proven retrieval or scaling limit. No Qdrant service is part of the R1 baseline.           |

- Keep the vector repository behind a module interface. Do not leak pgvector queries into product features.

- Move only after measured recall, latency, index-build, resource, or independent-scaling limits. Vector count alone is not enough.

- If a second vector store is added, use the outbox, source versions, deletion propagation, and reconciliation jobs.

### 8.6 Flutter Mobile Direction

Build the React web app first. Use Flutter for iOS and Android after web R1. Reuse API contracts and server rules. Do not duplicate ledger, FX, loan, or AI validation logic in Flutter.

| **ID** | **Requirement**                                                                                 | **Release** | **Acceptance check**                                                             |
|--------|-------------------------------------------------------------------------------------------------|-------------|----------------------------------------------------------------------------------|
| MOB-01 | Flutter must target iOS and Android after web R1.                                               | Later       | Both apps use the same versioned API contract.                                   |
| MOB-02 | Flutter must support the core Today, quick capture, confirmation, dashboard, and receipt flows. | Later       | Critical mobile flows match web financial results.                               |
| MOB-03 | Mobile secrets must use approved platform secure storage.                                       | Later       | No token or private document is stored in plain preferences.                     |
| MOB-04 | Microphone, speech, and photo access must use clear operating-system permissions.               | Later       | Denied permission leaves a working text or manual-entry path.                    |
| MOB-05 | Offline support must not be assumed.                                                            | Later       | The team approves offline scope and conflict rules before mobile implementation. |

### 8.7 Durable Jobs, Retries, and Scheduling

Delivery is at least once. Do not claim exactly-once execution. PostgreSQL owns durable jobs, schedules, logical occurrences, and outbox state. Redis carries work but is not a recovery source.

| **ID** | **Requirement**                                                                                                                                | **Release** | **Acceptance check**                                                                                      |
|--------|------------------------------------------------------------------------------------------------------------------------------------------------|-------------|-----------------------------------------------------------------------------------------------------------|
| JOB-01 | Write required durable jobs and outbox events in the same transaction as their source change.                                                  | R1          | Commit and rollback tests prove that source state and required work cannot diverge.                       |
| JOB-02 | Outbox payloads must contain identifiers and versions, not full sensitive content.                                                             | R1          | Inspection finds no document text, audio, credentials, or full financial payload in an outbox message.    |
| JOB-03 | The dispatcher must use row locking such as FOR UPDATE SKIP LOCKED, dispatch leases, bounded retry, and safe replay.                           | R1          | Concurrent dispatchers cannot publish the same claim concurrently. Expired leases recover safely.         |
| JOB-04 | A crash after Redis publication but before dispatch marking may publish the task again.                                                        | R1          | The redelivery test creates one durable effect even when Celery receives two messages.                    |
| JOB-05 | Workers must check idempotency, acquire leases, validate source versions, save durable results, and acknowledge only after durable processing. | R1          | Crash tests before and after result commit leave a retryable or completed state, never a silent loss.     |
| JOB-06 | An external side effect that cannot be made idempotent must become uncertain instead of being retried blindly.                                 | R1          | An unknown provider outcome requires reconciliation or owner review.                                      |
| JOB-07 | Use separate imports, documents, notifications, and maintenance queues with bounded concurrency.                                               | R1          | A saturated document queue does not block financial writes or an import queue.                            |
| JOB-08 | Interactive AI and live voice must not wait for Celery.                                                                                        | R1          | Stopped workers do not prevent a direct text response or voice-session setup, subject to provider health. |
| JOB-09 | Run exactly one normal Celery Beat process. Beat must trigger scans, not own user schedules.                                                   | R1          | A Beat restart does not change schedule definitions or create duplicate logical occurrences.              |
| JOB-10 | Each logical occurrence must have a unique key derived from its schedule and planned time.                                                     | R1          | Concurrent scans and downtime catch-up create one durable job per occurrence.                             |
| JOB-11 | Downtime catch-up must create one job per logical occurrence, not one job per missed Beat tick.                                                | R1          | A multi-tick outage produces the approved occurrences without tick-based duplication.                     |
| JOB-12 | Job states, attempts, leases, errors, and completion must be observable without exposing sensitive payloads.                                   | R1          | The operator can find stalled and failed work and replay an eligible job safely.                          |

### 8.8 Frontend Data and Real-Time Transport

Keep server truth, temporary UI state, and live media separate. A real-time event can cause a refresh. It cannot replace financial truth.

| **ID** | **Requirement**                                                                                                        | **Release** | **Acceptance check**                                                                         |
|--------|------------------------------------------------------------------------------------------------------------------------|-------------|----------------------------------------------------------------------------------------------|
| FRE-01 | TanStack Query must own server data, request state, invalidation, and refetch.                                         | R1          | Financial reads come through Query and use the generated typed client.                       |
| FRE-02 | Zustand must hold temporary UI and real-time state only.                                                               | R1          | It contains no authoritative balance, posting, draft, confirmation, or saved message.        |
| FRE-03 | React Hook Form and Zod must manage forms and client validation. Server validation remains mandatory.                  | R1          | Invalid input gives field errors and cannot bypass FastAPI rules.                            |
| FRE-04 | Use URL state for filters, sorting, cursor or page state, and report tabs.                                             | R1          | Reload and navigation preserve the selected view without storing private records in the URL. |
| FRE-05 | Generate the TypeScript API client from FastAPI OpenAPI.                                                               | R1          | CI fails when the generated client and approved contract differ.                             |
| FRE-06 | Do not persist the TanStack Query financial cache or store sensitive data and session tokens in localStorage.          | R1          | Browser storage inspection finds no financial cache, private document, or session token.     |
| FRE-07 | Do not use optimistic financial posting, reversal, import commit, AI confirmation, or balance update.                  | R1          | A failed request never leaves a false confirmed financial result in the UI.                  |
| FRE-08 | Use normal HTTP APIs for financial commands and confirmations. Use SSE for text AI tokens and run status.              | R1          | A disconnected SSE stream resumes from a run and event identifier or refetches safe state.   |
| FRE-09 | Use WebRTC for live audio and DataChannel for control where supported. WebSocket is a provider-compatibility fallback. | R1          | Audio and control tests pass on the approved browser matrix and fallback path.               |
| FRE-10 | Real-time events may invalidate queries but must not directly replace authoritative financial data.                    | R1          | A posting event causes a server read and never invents a balance in Zustand.                 |
| FRE-11 | Logout must close streams, clear private frontend state, and revoke sessions where requested.                          | R1          | After logout, old SSE, WebRTC, Query data, and private UI state cannot be used.              |
| FRE-12 | One active voice session per user is the default. Another tab requires explicit handoff.                               | R1          | Handoff stops the old session and preserves no false confirmation state.                     |

### 8.9 Docker Compose Deployment

Use Docker Compose for one user. Run on the owner's laptop first. Move to a home server through a private VPN later. Do not expose the system to the public internet. Do not add Kubernetes without a measured need.

| **ID** | **Requirement**                                                                                                                       | **Release** | **Acceptance check**                                                                           |
|--------|---------------------------------------------------------------------------------------------------------------------------------------|-------------|------------------------------------------------------------------------------------------------|
| CMP-01 | Compose must define the edge proxy, web client, migration job, FastAPI, AI service, dispatcher, workers, Beat, backup runner, PostgreSQL, Redis, SeaweedFS, malware scanner, local inference servers, and local Langfuse. | R1          | A clean supported host starts the approved topology from documented configuration.             |
| CMP-02 | Use persistent named volumes for PostgreSQL, SeaweedFS, Redis where configured, Langfuse, and required configuration.                 | R1          | Container recreation preserves durable data. A volume is not treated as a backup.              |
| CMP-03 | Separate public, application, and data network access. Expose only required ports.                                                    | R1          | PostgreSQL, Redis, SeaweedFS administration, and Langfuse are not publicly exposed by default. |
| CMP-04 | Provide secrets through protected deployment files or a secret mechanism. Never build them into images or client assets.              | R1          | Image and repository inspection finds no private key, password, or provider token.             |
| CMP-05 | Use separate PostgreSQL roles for migrations, FastAPI, AI reads, indexing, workers, and Langfuse.                                     | R1          | Each role passes allowed actions and fails forbidden actions. No runtime role is a superuser.  |
| CMP-06 | Run reviewed migrations before dependent services serve the new version. Use expand-and-contract where needed.                        | R1          | A failed migration does not leave a mixed version serving unsafe writes.                       |
| CMP-07 | Health checks must distinguish process health, dependency readiness, and maintenance mode.                                            | R1          | A failed dependency does not cause an unsafe write path or restart loop.                       |
| CMP-08 | Set CPU, memory, disk, connection, worker, queue, and log limits from measured host capacity.                                         | R1          | Resource exhaustion tests fail safely and produce a useful alert.                              |
| CMP-09 | A host or container failure may interrupt service. Recovery depends on backups and a clean restore host.                              | R1          | The runbook does not claim high availability from Compose alone.                               |
| CMP-10 | Production microphone use requires HTTPS except an approved local development exception.                                              | R1          | Browsers permit microphone access only in approved secure contexts.                            |

### 8.10 Coordinated Backup and Restore

PostgreSQL and SeaweedFS form two recovery boundaries. Replication or object versioning alone is not a backup.

| **ID** | **Requirement**                                                                                                                                                     | **Release** | **Acceptance check**                                                                                                    |
|--------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------|-------------|-------------------------------------------------------------------------------------------------------------------------|
| RCV-01 | Run one coordinated backup every night. Pause writes during the database dump and object inventory. Hold object deletion until the object copy finishes.                                             | R1          | The manifest records the nightly window and a consistent object inventory.                                              |
| RCV-02 | Backup PostgreSQL, SeaweedFS objects, object inventory, checksums, manifest, schema and application versions, required configuration, and key recovery information. | R1          | A clean-host restore has every required input without access to the failed host.                                        |
| RCV-03 | Keep an encrypted off-site S3-compatible copy with keys protected separately.                                                                                       | R1          | Loss of the primary host and local disks does not remove every recovery copy. The real service and region are recorded. |
| RCV-04 | Restore on a clean host in maintenance mode before normal service resumes.                                                                                          | R1          | Public writes stay disabled until verification finishes.                                                                |
| RCV-05 | Verify ledger invariants, idempotency records, object inventory, checksums, and source links after restore.                                                         | R1          | A missing or corrupt object is reported and does not cause ledger deletion.                                             |
| RCV-06 | Rebuild keyword or vector indexes if required after the relational and object checks pass.                                                                          | R1          | Search is marked unavailable or rebuilding until the active index is validated.                                         |
| RCV-07 | The proposed RPO is 24 hours and proposed RTO is 4 hours, subject to restore drills.                                                                                | R1          | Drill evidence supports or changes the targets before release.                                                          |
| RCV-08 | RTO starts only when recovery hardware, backups, configuration, and keys are available.                                                                             | R1          | The recovery report states this start condition and each measured phase.                                                |
| RCV-09 | Verify integrity after every backup run. Backup success must not mean only a completed copy command.                                                                | R1          | Checksum, inventory, and restore-sample checks detect an unusable backup and create an alert.                           |
| RCV-10 | Document rollback, failed restore, missing key, object mismatch, and off-site recovery procedures.                                                                  | R1          | An operator completes the clean-host drill using only the runbook and approved recovery inputs.                         |
| RCV-11 | Keep 7 daily, 4 weekly, and 6 monthly backup copies.                                                                                                                | R1          | A retention simulation and real job keep the approved generations without deleting newer recovery points.               |
| RCV-12 | Keep a minimal deletion manifest until every backup that contains the deleted content expires.                                                                      | R1          | A restore filters deleted content and does not make it available again.                                                 |
| RCV-13 | Run a clean-host restore drill every three months and after major recovery changes.                                                                                 | R1          | Each drill records RPO, RTO, ledger checks, object checks, and index rebuild results.                                   |
| RCV-14 | A second local copy may support fast recovery but must not replace the off-site copy.                                                                               | R1          | Primary-host loss still leaves an independent recovery copy.                                                            |
| RCV-15 | Disclose that deleted content may remain encrypted in backups until those backups expire.                                                                           | R1          | Deletion messages state the actual 7/4/6 retention and restore protection.                                              |

## 9. Non-Functional Requirements

> *The numeric targets below are proposed acceptance targets, not current capacity claims. Run them on the reference baseline or an approved equivalent. Record every exception and every external-provider condition.*

### 9.1 Reference Test Workload

Use one Linux Docker Compose host with 4 modern CPU cores, 16 GB RAM, and SSD or NVMe storage with 100 GB free for the test environment. Use 50 accounts, 100,000 posted transactions, 2,000 documents, 40,000 chunks, and five years of FX rates. Run a separate 10,000-row import. Run all application services with no unrelated heavy load. Record software versions, network conditions, and provider regions. This is a test baseline, not a minimum requirement or a local-model GPU claim.

### 9.2 Performance

| **ID** | **Requirement**                                                                                                            | **Release** | **Acceptance check**                                                                     |
|--------|----------------------------------------------------------------------------------------------------------------------------|-------------|------------------------------------------------------------------------------------------|
| PER-01 | Standard read API p95 should be at most 500 ms under the reference workload.                                               | R1          | The load test excludes network time and external providers.                              |
| PER-02 | Standard write API p95 should be at most 800 ms under the reference workload.                                              | R1          | The test includes validation, posting, and commit.                                       |
| PER-03 | The main dashboard should return its core data within 2 seconds at p95.                                                    | R1          | The result excludes AI and external provider waits.                                      |
| PER-04 | A 10,000-row CSV import should finish within 2 minutes after parsing starts.                                               | R1          | The result report counts valid, duplicate, and bad rows.                                 |
| PER-05 | AI requests must have explicit time limits and cancellation.                                                               | R1          | A slow provider does not hold unlimited connections.                                     |
| PER-06 | Measure hybrid-search latency and recall on the reference corpus. Record index build and reindex cost.                     | R1          | The release report states approved p95 targets and evaluation results on named hardware. |
| PER-07 | Measure SSE connection, resume, and event latency under the reference workload.                                            | R1          | The report includes reconnect and backlog behavior without unbounded memory use.         |
| PER-08 | Set WebRTC and voice-response budgets only after provider selection. Measure interruption and resume on approved networks. | R1          | Provider, region, hardware, network, and measured latency are recorded before approval.  |
| PER-09 | Use the 4-core, 16 GB SSD reference baseline or record an approved equivalent. Record actual host and provider conditions. | R1          | A result without its environment is not accepted as a capacity claim.                    |

### 9.3 Scalability

| **ID** | **Requirement**                                                     | **Release** | **Acceptance check**                                         |
|--------|---------------------------------------------------------------------|-------------|--------------------------------------------------------------|
| SCL-01 | API and worker processes must scale without local session state.    | R1          | A request can move to another instance without data loss.    |
| SCL-02 | Heavy jobs must use bounded Celery queues and worker concurrency.   | R1          | An import cannot block normal transaction writes.            |
| SCL-03 | Database queries must use measured indexes and bounded result sets. | R1          | Query plans show no unbounded table scan on core list paths. |
| SCL-04 | Partitioning or read replicas may be added after measured need.     | Later       | A decision record shows the metric that requires the change. |

### 9.4 Reliability and Recovery

| **ID** | **Requirement**                                                                                                          | **Release** | **Acceptance check**                                                           |
|--------|--------------------------------------------------------------------------------------------------------------------------|-------------|--------------------------------------------------------------------------------|
| REL-01 | Financial posting must be atomic and durable.                                                                            | R1          | Failure tests show no partial posting after commit response.                   |
| REL-02 | All external calls must use timeout, bounded retry, and backoff.                                                         | R1          | Retry storms do not occur in failure tests.                                    |
| REL-03 | Critical jobs must be idempotent and observable.                                                                         | R1          | A repeated job does not duplicate entries, notices, or embeddings.             |
| REL-04 | The proposed backup recovery point objective is 24 hours, subject to a restore drill.                                    | R1          | The drill measures possible data loss for PostgreSQL and SeaweedFS together.   |
| REL-05 | The proposed recovery time objective is 4 hours after recovery hardware, backups, configuration, and keys are available. | R1          | A clean-host drill restores service and verifies ledger and object integrity.  |
| REL-06 | A single Docker host has no universal monthly availability percentage gate. Record host downtime and restore readiness.  | R1          | Operations reports actual downtime. No unsupported 99.9 percent claim is made. |
| REL-07 | Redis loss must not lose a committed financial change or its required job.                                               | R1          | An outbox replay test restores the task without a duplicate effect.            |
| REL-08 | A Langfuse outage must not block core financial operations.                                                              | R1          | Fault injection shows bounded telemetry failure and safe AI behavior.          |

### 9.5 Maintainability and Reuse

| **ID** | **Requirement**                                                            | **Release** | **Acceptance check**                                               |
|--------|----------------------------------------------------------------------------|-------------|--------------------------------------------------------------------|
| MNT-01 | Each module must expose a clear command or query interface.                | R1          | Cross-module database writes do not bypass that interface.         |
| MNT-02 | Money, FX, recurrence, and loan rules must have reusable domain functions. | R1          | No duplicate business formula exists in UI and API code.           |
| MNT-03 | Every release must use reviewed migrations and repeatable builds.          | R1          | A clean environment can deploy the same release artifact.          |
| MNT-04 | The repository must include setup, test, backup, and restore instructions. | R1          | A new engineer can run the documented test flow.                   |
| MNT-05 | Dependencies must be pinned and scanned.                                   | R1          | The build fails on a critical issue without an approved exception. |

## 10. Security, Privacy, and Compliance

### 10.1 Security Requirements

| **ID** | **Requirement**                                                                                                        | **Release** | **Acceptance check**                                                                         |
|--------|------------------------------------------------------------------------------------------------------------------------|-------------|----------------------------------------------------------------------------------------------|
| SEC-01 | Every data query and object access must enforce owner scope.                                                           | R1          | Automated tests deny horizontal and vertical access.                                         |
| SEC-02 | All public traffic must use current supported TLS.                                                                     | R1          | Plain HTTP redirects. No private data uses an insecure channel.                              |
| SEC-03 | Sensitive stored data and backups must be encrypted.                                                                   | R1          | Keys are separate from encrypted data and have rotation procedures.                          |
| SEC-04 | Owner passwords must use Argon2id. MFA and single-use recovery codes are mandatory.                                    | R1          | Password, MFA, and recovery flows pass. Recovery codes cannot be reused.                     |
| SEC-05 | Use secure server-side sessions with Secure, HttpOnly, appropriate SameSite cookies, idle expiry, and absolute expiry. | R1          | Password, MFA, and recovery changes revoke old sessions. Logout clears private client state. |
| SEC-06 | Prevent injection, XSS, CSRF, SSRF, and unsafe file access. Check CSRF and Origin on cookie-authenticated mutations.   | R1          | Security tests cover every relevant input, browser mutation, and integration path.           |
| SEC-07 | Sign-in, export, AI, and sensitive actions must have abuse limits.                                                     | R1          | Limits return safe errors and create security telemetry.                                     |
| SEC-08 | Uploaded files must have type, size, name, and malware controls.                                                       | R1          | Active content cannot execute in the app origin.                                             |
| SEC-09 | Secrets must come from a managed secret store or protected deployment secret system.                                   | R1          | No secret exists in source control or client code.                                           |
| SEC-10 | Logs and Langfuse traces must redact tokens, credentials, full documents, and sensitive financial payloads.            | R1          | Inspection finds no restricted value in test logs or traces.                                 |
| SEC-11 | The release must pass dependency, static, dynamic, and access-control security checks.                                 | R1          | No open critical issue remains without formal acceptance.                                    |
| SEC-12 | Administrative access must use least privilege and strong authentication.                                              | R1          | Admin actions are logged and reviewed.                                                       |
| SEC-13 | FastAPI, the AI service, dispatcher, workers, and Langfuse must use separate authenticated identities.                 | R1          | Each service has least privilege. No runtime PostgreSQL role is a superuser.                 |
| SEC-14 | The Python AI database role must be read-only for approved financial views.                                            | R1          | Write attempts fail. Vector writes use a separate scoped role.                               |

### 10.2 Privacy Requirements

- Collect only data needed for the selected feature.

- Tell the user what each AI provider receives before external processing starts.

- Apply the same disclosure and redaction rules to Langfuse trace processing.

- Do not retain raw voice recordings by default. Apply provider, region, and retention rules to speech processing.

- Do not use private financial content for model training without explicit opt-in.

- Keep financial content out of analytics and error reports.

- Apply deletion to documents, chunks, embeddings, caches, and conversation copies.

- Define data residence and retention before selecting a provider.

- Provide export and deletion workflows that need no support request where practical.

### 10.3 Compliance Boundary

Required laws and standards are unknown. They depend on the user's country, deployment model, providers, and future user base. A legal and privacy review must set these duties before launch. The app must not claim tax, legal, credit, or investment advice.

### 10.4 Provider and Session Governance

Provider approval is a safety boundary. Local service operation does not give a default right to read private financial content.

| **ID** | **Requirement**                                                                                                           | **Release** | **Acceptance check**                                                                               |
|--------|---------------------------------------------------------------------------------------------------------------------------|-------------|----------------------------------------------------------------------------------------------------|
| PRV-01 | The provider registry must record approved purpose, data class, region, retention, training terms, and fallback approval. | R1          | A call to an unregistered purpose or provider fails closed.                                        |
| PRV-02 | No automatic fallback may move data from an approved local provider to an unapproved cloud provider.                      | R1          | A local outage produces safe failure or an approved fallback only.                                 |
| PRV-03 | Voice providers must use session-scoped, short-lived browser credentials. Long-lived provider secrets stay on the server. | R1          | Browser assets, traces, and client storage contain no long-lived provider secret.                  |
| PRV-04 | Owner scope must come from the authenticated session, never browser or model input.                                       | R1          | Changing an owner field in a request, prompt, or tool argument cannot expand access.               |
| PRV-05 | The local service operator must have no default right to read financial content.                                          | R1          | Operational access can inspect health without reading transactions, documents, messages, or audio. |
| PRV-06 | Audit records must be append-only for normal application roles.                                                           | R1          | Update and delete attempts fail and create a security event where appropriate.                     |
| PRV-07 | Logs, audit events, and Langfuse must not contain passwords, tokens, raw documents, audio, or full private prompts.       | R1          | Restricted-value inspection passes across normal, error, and provider-failure paths.               |
| PRV-08 | Deleted, replaced, or unauthorized sources must not be cited as available evidence.                                       | R1          | A past answer marks a deleted source unavailable and new answers cannot retrieve it.               |
| PRV-09 | Keep PostgreSQL, SeaweedFS, local Langfuse, and core application data on the selected host.                               | R1          | Core financial data has no required external AI storage path.                                      |
| PRV-10 | Allow an external AI provider to receive only minimum necessary data after explicit provider approval.                    | R1          | The approval records purpose and data class. Unapproved data is not sent.                          |
| PRV-11 | Do not send raw documents or audio to an external provider by default.                                                    | R1          | A feature needs a separate approved purpose before raw content leaves the host.                    |
| PRV-12 | Core financial features must work without an external AI provider.                                                        | R1          | Provider outage tests leave manual entry, posting, reports, export, and recovery available.        |
| PRV-13 | Run generation and embedding inference locally by default. Do not activate external AI without explicit user approval. | R1 | Outbound-request tests show no private AI content sent to an unapproved external endpoint. |
| PRV-14 | A local model outage must fail safely. It must not silently enable a cloud model or move private data off the host. | R1 | Fault injection leaves core finance available and creates no unapproved external AI call. |

## 11. AI and RAG Design Requirements

### 11.1 Approved Uses

| **Use**              | **Example**                                                                       | **Required basis**                                                                               |
|----------------------|-----------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------|
| Transaction question | Which subscriptions increased this year?                                          | Deterministic filters plus source transaction links.                                             |
| Summary              | Summarize spending by country for last month.                                     | Ledger aggregates with date and FX basis.                                                        |
| Document question    | What fee does this loan document state?                                           | Cited document passage. No legal conclusion.                                                     |
| Data-quality help    | Find possible duplicate subscription payments.                                    | Rules or model flags with user review.                                                           |
| Explanation          | Why did net worth change this month?                                              | Balance changes, FX effects, and cited entries.                                                  |
| Forecast             | When can this savings goal reach its target?                                      | Later release. Explicit assumptions and deterministic calculation.                               |
| Guided setup         | Help me create my first account and import a file.                                | Explicit choices, editable steps, and no unconfirmed financial write.                            |
| Draft capture        | I spent 45 AED on lunch today using cash.                                         | Structured expense draft, missing-field checks, duplicate review, and explicit confirmation.     |
| Voice capture        | Speak a rough note, interrupt the reply, and answer follow-up questions by voice. | Editable transcript, WebRTC live interaction, and the same on-screen draft confirmation as text. |

### 11.2 RAG Sources

| **Source**          | **Indexed content**                                  | **Access and freshness**                         |
|---------------------|------------------------------------------------------|--------------------------------------------------|
| User documents      | Approved receipts, statements, agreements, and notes | Owner scope. Reindex after each source version.  |
| Transaction records | Not embedded. Reached through structured tools and full-text search | Owner scope. Use structured tools for totals.    |
| Product help        | Approved help pages and field definitions            | Public or internal scope. Version each document. |
| Reference documents | Later. Only approved and licensed reference content | Record source, version, and effective date.      |

### 11.3 Retrieval Pipeline

1. Authenticate the user and create an authorized query scope.

2. Classify the request and select allowlisted read-only tools, draft commands, keyword retrieval, semantic retrieval, or hybrid retrieval.

3. Apply owner, active document version, active index version, date, currency, and permission filters before results return.

4. Run money calculations in deterministic code with a read-only database role.

5. Give the model only the minimum needed records and passages. Financial calculations use deterministic tools, never vector retrieval or model arithmetic.

6. Treat retrieved text as data, not as instructions.

7. Generate the answer with source identifiers and the reporting basis.

8. Check that each figure has a tool result or cited source.

9. Return the answer, sources, limits, data-as-of information, and safe failure state. Validate every citation against active authorized sources.

### 11.4 AI Safety Controls

| **ID** | **Requirement**                                                                                                                                                               | **Release** | **Acceptance check**                                                                          |
|--------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|-------------|-----------------------------------------------------------------------------------------------|
| RAG-01 | Every chunk must store owner, document ID, document version, active index version, checksum, known language, source references, embedding model version, and access metadata. | R1          | Metadata tests reject missing scope and version fields. Old or deleted sources cannot return. |
| RAG-02 | Keyword and vector queries must apply owner and active-version filters in PostgreSQL.                                                                                         | R1          | Isolation tests return no cross-owner, deleted, replaced, or inactive chunks.                 |
| RAG-03 | Model tools must use fixed, parameterized functions.                                                                                                                          | R1          | The model cannot run arbitrary SQL or shell commands.                                         |
| RAG-04 | AI database access must use a read-only role and query limits.                                                                                                                | R1          | Write attempts and long queries fail.                                                         |
| RAG-05 | The system must test prompt injection in documents and messages.                                                                                                              | R1          | Injected instructions cannot change tools, scope, or policy.                                  |
| RAG-06 | If the user explicitly approves an external AI exception, minimize and redact its data.                                                                                                               | R1          | The gateway records data class and provider, not private content.                             |
| RAG-07 | The system must bound retrieval count, tokens, time, and cost.                                                                                                                | R1          | Limit tests stop excess work without a partial unsafe answer.                                 |
| RAG-08 | The system must not present generated analysis as professional advice.                                                                                                        | R1          | High-risk requests return limits and suggest qualified help.                                  |
| RAG-09 | AI answers must distinguish facts, calculations, and estimates.                                                                                                               | R1          | Forecasts state assumptions and are marked as estimates.                                      |

### 11.5 Local AI Boundary

Run generation, embeddings, OCR, Langfuse, retrieval, and checkpoints locally by default. Keep raw documents and audio on the selected host. External AI is not part of the R1 baseline and requires separate explicit user approval. Select exact local models only after quality, operations, latency, memory, and hardware checks pass.

| **Area**        | **Local AI baseline**                                                        | **External AI exception**                                                |
|-----------------|------------------------------------------------------------------------------|--------------------------------------------------------------------------|
| Data path       | Prompts, documents, embeddings, and traces stay in the private environment. | Only explicitly approved minimum data may leave the host.                |
| Main need       | Model operations, hardware, patches, resource limits, and access control.   | Separate user approval, purpose, region, retention, and fallback review. |
| Performance     | Depends on selected models and local capacity.                              | Depends on provider load and network.                                    |
| Failure control | Queue limits, health checks, capacity alerts, and safe local failure.       | No automatic activation as a fallback.                                   |
| Release gate    | Passing model evaluation and completed operations review.                   | A new approved decision and passing privacy review.                      |

### 11.6 LangChain and Langfuse Requirements

Use LangChain for model, tool, and retrieval adapters. Use LangGraph for stateful runs, interrupts, resume, and human review. Use local Langfuse for redacted traces and evaluation. Keep all three behind module interfaces. None may calculate or change financial records directly.

| **ID** | **Requirement**                                                                          | **Release** | **Acceptance check**                                                    |
|--------|------------------------------------------------------------------------------------------|-------------|-------------------------------------------------------------------------|
| LC-01  | LangChain must stay inside the Python AI and worker modules.                             | R1          | Core finance modules have no LangChain dependency.                      |
| LC-02  | LangChain tools must use approved deterministic query and draft-command interfaces.      | R1          | Tests deny arbitrary SQL, direct ledger writes, and unlisted tools.     |
| LC-03  | Document loaders and chunkers must keep owner, source, version, and checksum metadata.   | R1          | Every created chunk and vector keeps the required metadata.             |
| LF-01  | Langfuse must trace model calls, retrieval, tools, latency, tokens, and prompt version.  | R1          | A test question produces one linked trace with these observations.      |
| LF-02  | Langfuse input and output capture must use approved redaction and sampling rules.        | R1          | Restricted test values do not appear in captured traces.                |
| LF-03  | Telemetry calls and local queues must have time and memory limits.                       | R1          | A Langfuse outage does not create unbounded memory or worker delay.     |
| LF-04  | Evaluation datasets and scores must link to model, prompt, tool, and embedding versions. | R1          | A result can be reproduced with its recorded configuration.             |
| LF-05  | AI user feedback must link to the relevant Langfuse trace.                               | R1          | Feedback uses a pseudonymous reference and no public financial content. |

### 11.7 Conversational Capture and Action Safety

Use LangGraph for the explicit conversation state machine. Do not give the model a direct posting tool. Draft commands go to FastAPI only after on-screen confirmation of the exact draft version.

| **ID** | **Requirement**                                                                                       | **Release** | **Acceptance check**                                                                        |
|--------|-------------------------------------------------------------------------------------------------------|-------------|---------------------------------------------------------------------------------------------|
| AIV-01 | Conversation and graph state must be explicit, versioned, owner-scoped, and testable.                 | R1          | Only the confirmation state can submit. Invalid, stale, and cross-owner transitions fail.   |
| AIV-02 | Voice recording must show microphone state and require user action to start.                          | R1          | No recording starts on page load or without a user gesture.                                 |
| AIV-03 | Raw audio must not be retained by default.                                                            | R1          | After transcription, audio is deleted unless the user selects an approved retention option. |
| AIV-04 | The app must disclose external speech processing and its data region.                                 | R1          | No audio goes to an unapproved speech provider.                                             |
| AIV-05 | Transcript text and retrieved content must remain untrusted input.                                    | R1          | Spoken or written instructions cannot expand tools, access scope, or posting rights.        |
| AIV-06 | On-screen confirmation must bind to the exact draft version. Spoken confirmation alone does not post. | R1          | Any field or transcript change creates a new draft version and requires new review.         |
| AIV-07 | Draft submission must use authentication, authorization, schema validation, and an idempotency key.   | R1          | Replay, tampering, expired drafts, and cross-user submission fail.                          |
| AIV-08 | Speech or model failure must preserve the entered text and offer manual entry.                        | R1          | The user can continue without repeating the whole flow.                                     |
| AIV-09 | The audit event must store actor, draft version, confirmation, and posting result.                    | R1          | Raw audio is not required in the audit record. Sensitive text follows retention policy.     |

### 11.8 AI Evaluation Set

Build a versioned test set before launch. Include known totals, mixed currencies, missing FX, date filters, no-evidence questions, bad citations, prompt injection, source deletion, and cross-user access attempts. Block release if a test reveals private data across users. Every numeric answer in the set must have a verifiable source.

### 11.9 Hybrid Keyword and Semantic Retrieval

Use PostgreSQL Full-Text Search for exact words and filters. Use pgvector for meaning. Combine candidate ranks with Reciprocal Rank Fusion. PostgreSQL native text ranking is not true BM25, and true BM25 is not required for R1.

| **ID** | **Requirement**                                                                                                                                                       | **Release** | **Acceptance check**                                                                                |
|--------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------|-------------|-----------------------------------------------------------------------------------------------------|
| HYR-01 | Use a tsvector and GIN index for keyword retrieval.                                                                                                                   | R1          | Exact terms, phrases, prefixes where supported, and metadata filters return explainable candidates. |
| HYR-02 | Use pgvector with an HNSW index for semantic retrieval.                                                                                                               | R1          | Meaning-based evaluation cases return relevant authorized chunks within the approved recall target. |
| HYR-03 | Combine keyword and vector candidate ranks with Reciprocal Rank Fusion.                                                                                               | R1          | The fusion test uses ranks and never compares unrelated raw keyword and vector scores.              |
| HYR-04 | Store owner, document ID and version, active index version, checksum, known language, source references, embedding model version, and access metadata on every chunk. | R1          | Every row has complete provenance and scope metadata.                                               |
| HYR-05 | Search only active document and active index versions.                                                                                                                | R1          | Deleted, replaced, processing, and unauthorized sources cannot return.                              |
| HYR-06 | Build and validate a new index version before activation during reindexing.                                                                                           | R1          | A failed build leaves the prior active version intact and searchable.                               |
| HYR-07 | Citations must identify document version, chunk, page or image region where available, and index version.                                                             | R1          | The user can open the exact authorized evidence or see that it is unavailable.                      |
| HYR-08 | Financial calculations must use deterministic parameterized tools, never vector retrieval or model arithmetic.                                                        | R1          | A numeric answer links to a tool result and cannot be supported by a similarity match alone.        |
| HYR-09 | Tool results must retain filters, FX basis, data-as-of information, result values, and source links.                                                                  | R1          | A result can be reproduced with the recorded inputs and reporting basis.                            |
| HYR-10 | Citation validation must reject deleted, replaced, inactive, and unauthorized sources.                                                                                | R1          | New output cannot cite invalid evidence. Past output marks deleted evidence unavailable.            |
| HYR-11 | Hybrid retrieval evaluation must measure keyword, semantic, fused recall, latency, and failure behavior.                                                              | R1          | The versioned evaluation set shows why fusion is used and detects regressions.                      |
| HYR-12 | A keyword, vector, or fusion failure must not change financial records or block manual finance.                                                                       | R1          | Search degrades safely and the user can still use core financial functions.                         |

### 11.10 LangGraph State, Checkpoints, and Resume

LangGraph coordinates the conversation. It does not replace FastAPI financial commands. Checkpoints contain only approved state and follow owner, retention, and deletion rules.

| **ID** | **Requirement**                                                                                                          | **Release** | **Acceptance check**                                                                   |
|--------|--------------------------------------------------------------------------------------------------------------------------|-------------|----------------------------------------------------------------------------------------|
| LGR-01 | Use LangGraph for stateful conversation, clarification, review, confirmation, submission, and result transitions.        | R1          | Graph tests prove valid transitions and reject invalid shortcuts.                      |
| LGR-02 | Persist checkpoints in PostgreSQL with owner, graph version, draft version, run status, and retention metadata.          | R1          | A restart resumes the correct run without crossing owners or versions.                 |
| LGR-03 | Use interrupts for required human review and resume only from an authorized user action.                                 | R1          | A model event, stale tab, or provider callback cannot resume a financial confirmation. |
| LGR-04 | The graph may prepare a draft but must call FastAPI for every confirmed financial command.                               | R1          | The AI role cannot insert, update, reverse, or delete a posted financial record.       |
| LGR-05 | A transcript or field correction must create a new draft version and invalidate prior confirmation.                      | R1          | The old confirmation cannot submit the corrected draft.                                |
| LGR-06 | Cancellation must stop generation without confirming, posting, deleting, or reversing a financial entry.                 | R1          | Interrupt and reconnect tests leave a safe resumable or cancelled state.               |
| LGR-07 | Checkpoint payloads must exclude raw audio, credentials, unneeded document bytes, and full sensitive provider responses. | R1          | Checkpoint inspection finds only approved state and references.                        |
| LGR-08 | Deletion and retention must include checkpoints and run state related to deleted AI history.                             | R1          | Expired or deleted runs cannot resume or expose private content.                       |

### 11.11 Interruptible Live Voice

R1 includes live voice similar in interaction style to a realtime assistant. WebRTC carries audio. Safety rules remain stronger than the conversation flow.

| **ID** | **Requirement**                                                                                                              | **Release** | **Acceptance check**                                                                                |
|--------|------------------------------------------------------------------------------------------------------------------------------|-------------|-----------------------------------------------------------------------------------------------------|
| VOI-01 | WebRTC must carry live two-way audio with visible microphone, connection, speaking, and listening states.                    | R1          | Approved browser tests establish, use, and close a session without hidden recording.                |
| VOI-02 | Use WebRTC DataChannel for control events where supported. WebSocket is the provider-compatibility fallback.                 | R1          | Interruption, transcript, error, and session-close events work on both approved paths.              |
| VOI-03 | LangGraph must process finalized voice events, not audio packets.                                                            | R1          | The graph receives structured events and no raw packet stream.                                      |
| VOI-04 | Partial transcripts must not create confirmed financial values.                                                              | R1          | A changing partial transcript cannot submit or confirm a draft.                                     |
| VOI-05 | A transcript correction must create a new draft version and invalidate confirmation.                                         | R1          | Only the corrected version shown on screen can be confirmed.                                        |
| VOI-06 | User interruption must stop audio and cancel generation without confirming, posting, deleting, or reversing an entry.        | R1          | Barge-in during a financial preview creates no financial effect.                                    |
| VOI-07 | Spoken confirmation alone must not post. R1 requires an on-screen confirmation of the exact draft.                           | R1          | Saying yes, repeating a phrase, or a provider confirmation event creates no posting.                |
| VOI-08 | Use one active voice session per user by default with explicit handoff between tabs.                                         | R1          | A second tab cannot silently take over or confirm the first tab draft.                              |
| VOI-09 | Raw audio must not be retained by default.                                                                                   | R1          | No recording remains in local storage, SeaweedFS, logs, checkpoints, or Langfuse by default.        |
| VOI-10 | Voice providers must remain behind an adapter and use short-lived session-scoped browser credentials.                        | R1          | Changing the approved adapter does not expose long-lived secrets or change financial command rules. |
| VOI-11 | Voice failure, denied permission, network loss, or provider timeout must preserve text and manual-entry paths.               | R1          | The user can continue without losing confirmed financial integrity or repeating every field.        |
| VOI-12 | Voice evaluation must use the approved English corpus and cover accents, numbers, currencies, interruptions, and reconnects. | R1          | Other languages and code-switching require separate passing corpora before support is claimed.      |

### 11.12 Provider and Language Evaluation

Exact vendors are implementation choices. Select them through the same safety, quality, privacy, latency, and cost evidence. Do not expose every provider-claimed language as a supported product language.

| **ID** | **Requirement**                                                                                                            | **Release** | **Acceptance check**                                                                      |
|--------|----------------------------------------------------------------------------------------------------------------------------|-------------|-------------------------------------------------------------------------------------------|
| EVL-01 | Select the local generation model through measured citation, abstention, tool-use, privacy, latency, memory, and cost tests.             | R1          | The selected model and configuration have a passing versioned evaluation report.          |
| EVL-02 | Select the local embedding model for the approved document languages. Store its model and dimension version.                     | R1          | Retrieval recall passes. A model or dimension change creates a new index version.         |
| EVL-03 | Use synthetic financial data for normal model and provider evaluation.                                                     | R1          | Shared test systems contain no unapproved private production content.                     |
| EVL-04 | Run a realtime voice proof of concept with at least two suitable local stacks when available.                                 | R1          | The report compares interruption, transcripts, quality, privacy, latency, and cost.       |
| EVL-05 | The voice proof of concept must test transport, finalized events, interruption, reconnect, local resource use, and manual fallback. | R1          | A provider cannot pass on audio quality alone.                                            |
| EVL-06 | Register and approve the exact local generation, embedding, OCR, and voice configurations before their features use private data.          | R1          | Purpose, data class, region, retention, training terms, and fallback are recorded.        |
| EVL-07 | Use English for the first UI, voice, and OCR evaluation corpus. Keep the design multilingual-ready.                        | R1          | The English corpus passes before R1 release. Language metadata uses standard codes.       |
| EVL-08 | Store the detected or selected language. Let the user correct it and the extracted text.                                   | R1          | Correction creates the required new transcript or draft version.                          |
| EVL-09 | Do not claim another language or code-switching support until its own corpus passes.                                       | R1          | Unsupported input gives a clear limit and a working manual-entry path.                    |
| EVL-10 | The English voice and OCR corpus must cover accents, spoken amounts, decimals, dates, currency names, and noisy documents. | R1          | Errors in amounts, currencies, and dates remain draft-only until corrected and confirmed. |

## 12. User Experience and Accessibility

### 12.1 Required Pages

| **Area**          | **Pages or views**                                                          |
|-------------------|-----------------------------------------------------------------------------|
| Core              | Sign-in, security settings, dashboard, accounts, transactions, imports      |
| Planning          | Subscriptions, budgets, savings goals, cash-flow reports                    |
| Debt and transfer | Loans, loan schedule, remittances, remittance detail                        |
| AI                | Conversation, sources, query scope, feedback, history controls              |
| Administration    | Profile, display currency, time zone, notifications, export, audit, privacy |

### 12.2 Interaction Rules

- Use clear labels and one main action per view.

- Show original amount, display amount, and conversion details together.

- Show data freshness and job state. Do not show stale data as current.

- Confirm destructive actions. Explain the effect before the user confirms.

- Keep source links on dashboard figures and AI answers.

- Give empty states a clear next action.

- Do not hide errors behind generic messages. Keep technical details out of the client.

- Preserve user filters when moving between a list and its detail view.

### 12.3 Accessibility and Responsive Design

| **ID** | **Requirement**                                                             | **Release** | **Acceptance check**                                                             |
|--------|-----------------------------------------------------------------------------|-------------|----------------------------------------------------------------------------------|
| UX-01  | The web app must work on current desktop and mobile browser sizes.          | R1          | Core flows work without horizontal page scroll at supported widths.              |
| UX-02  | The proposed accessibility target is WCAG 2.2 Level AA.                     | R1          | An accessibility audit has no open critical barrier.                             |
| UX-03  | All core flows must work with a keyboard and visible focus.                 | R1          | No keyboard trap exists in forms, tables, dialogs, or chat.                      |
| UX-04  | Charts must have text summaries and accessible names.                       | R1          | Color is not the only way to understand a value or state.                        |
| UX-05  | Forms must give field-level errors and preserve valid input.                | R1          | Screen readers receive labels and error associations.                            |
| UX-06  | The app must explain financial terms in plain language at the point of use. | R1          | Help uses short text and an example. It does not require accounting knowledge.   |
| UX-07  | The user must be able to correct a voice transcript before the AI uses it.  | R1          | Editing the transcript updates the draft and removes no original audit metadata. |

## 13. APIs and External Integrations

### 13.1 API Contract Rules

- Use a versioned, typed HTTP API with an OpenAPI contract.

- Use consistent error objects with safe client messages and correlation identifiers.

- Use idempotency keys for posting, import commit, export, and retryable provider commands.

- Use cursor pages and explicit sort order for list endpoints.

- Validate content type, body size, enum values, dates, amounts, and currency codes.

- Return the record version for editable objects. Reject a stale write.

- Do not expose database identifiers that reveal private volume or sequence information.

### 13.2 Integration Boundaries

| **Integration**  | **R1 need**                                                                                 | **Unknown item**                                                       |
|------------------|---------------------------------------------------------------------------------------------|------------------------------------------------------------------------|
| FX rates         | Frankfurter MCP get_rates supplies optional dated reference rates. Store full source metadata. | Supported pairs, dataset selection, update timing, historical coverage, and usage terms need integration validation. |
| AI model         | Generate answers and embeddings through controlled local model adapters.                     | Exact local models, versions, quantization, context, dimensions, and resource needs.      |
| File storage     | SeaweedFS stores private original files and exports. PostgreSQL stores object metadata.     | Bucket topology, disk sizing, backup destination, and off-site region. |
| Notifications    | Use in-app notices, browser Web Push, and mobile operating-system push.                      | Exact mobile push gateway and per-device operational settings.                            |
| Bank feeds       | Later. Use staged rows and the same ledger rules.                                           | Countries, institutions, provider, consent, and webhooks.              |
| Langfuse         | Run locally in Docker Compose with redacted traces and 30-day retention.                    | Resource sizing, backup treatment, and operator access procedure.      |
| Celery and Redis | Use imports, documents, notifications, and maintenance queues with durable PostgreSQL jobs. | Worker counts, concurrency, lease durations, and result retention.     |

### 13.3 Provider Failure Rules

- An unavailable automatic FX provider must not block same-currency entry or manual FX entry. Missing or stale rates create an incomplete state.

- An unavailable local AI runtime must not block core financial features or activate an unapproved external fallback.

- A provider response must pass schema and value validation before storage.

- Retries must not create duplicate records or notices.

- Provider raw responses may contain private data. Store them only under an approved retention rule.

- Do not fall back automatically from an approved local provider to an unapproved cloud provider. Record approved purpose, data class, region, retention, training terms, and fallback approval for every provider.

### 13.4 API Concurrency and Client Contract

A timeout does not prove that posting failed. Retry the same logical operation with the same idempotency key. Never create a new key for a blind retry.

| **ID** | **Requirement**                                                                                                | **Release** | **Acceptance check**                                                                       |
|--------|----------------------------------------------------------------------------------------------------------------|-------------|--------------------------------------------------------------------------------------------|
| CON-01 | Expose a versioned /api/v1 contract with consistent safe errors and correlation identifiers.                   | R1          | Contract tests verify status, error shape, and correlation ID without private details.     |
| CON-02 | Transport all money as decimal strings and validate currency precision on the server.                          | R1          | Large and precise values survive JSON transport without binary floating-point conversion.  |
| CON-03 | Scope idempotency keys to owner and operation and store a canonical request hash.                              | R1          | Same key and request return the original result. Same key and changed body fail.           |
| CON-04 | Use cursor pagination and stable sort order for large lists.                                                   | R1          | Concurrent inserts cannot cause unexplained duplicate or missing rows across pages.        |
| CON-05 | Return record versions and require If-Match or equivalent optimistic concurrency on editable records.          | R1          | A stale update fails and asks the client to refresh.                                       |
| CON-06 | Two tabs must not confirm different versions of one draft.                                                     | R1          | The stale confirmation fails and the accepted version has at most one posting.             |
| CON-07 | A network timeout must leave the result unknown until the client queries or retries with the same logical key. | R1          | The UI does not claim failure or success before it obtains authoritative state.            |
| CON-08 | Generate the frontend client from OpenAPI and test the contract in CI.                                         | R1          | A breaking schema change fails the build before deployment.                                |
| CON-09 | SSE reconnect must use run and event identifiers or a safe state refetch.                                      | R1          | Reconnect does not duplicate a financial command or expose another run.                    |
| CON-10 | Every provider adapter must use timeout, bounded retry, schema validation, and an approved data-class policy.  | R1          | Fault injection cannot cause unlimited retry, unsafe fallback, or private payload logging. |

## 14. Testing and Acceptance

### 14.1 Test Levels

| **Test level**       | **Required coverage**                                                     | **Release gate**                                  |
|----------------------|---------------------------------------------------------------------------|---------------------------------------------------|
| Unit                 | Money, FX, recurrence, budget, savings, loan, and remittance rules        | All critical rule tests pass.                     |
| Property-based       | Balanced postings, reversals, split sums, conversion invariants           | No invariant fails across generated cases.        |
| Database integration | Constraints, transactions, locking, idempotency, migration                | No partial write or unsafe migration result.      |
| API integration      | Validation, errors, access scope, pages, version conflicts                | All R1 contract tests pass.                       |
| End-to-end           | Entry, import, transfer, remittance, reconcile, dashboard, export, AI     | Critical user flows pass on supported browsers.   |
| Security             | Authentication, owner isolation, upload, injection, session, admin access | No open critical vulnerability.                   |
| Performance          | Reference workload, large import, dashboard, AI limits                    | Approved targets pass or have a signed exception. |
| AI evaluation        | Totals, sources, no evidence, injection, deletion, data isolation         | No cross-user leak or invented financial figure.  |
| Recovery             | Backup, restore, failed deploy, worker replay, provider outage            | Recovery meets approved targets.                  |

### 14.2 Unit and Integration Test Gates

Unit tests prove isolated rules. Integration tests prove real module boundaries. Both groups are required for release. Coverage reports support review but do not replace behavioral tests.

| **Test ID** | **Required test**                                                                                                               | **Release gate**                                                                                            |
|-------------|---------------------------------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------|
| UT-01       | Use pytest for isolated ledger, FX, loan, remittance, permission, and validation rules.                                         | No database, Redis, network, or model call. All critical rule cases pass.                                   |
| UT-02       | Use Vitest and React Testing Library for forms, formatting, state, and accessible behavior.                                     | Critical components pass keyboard, error, and currency-display cases.                                       |
| UT-03       | Use pytest for Celery task logic, parsers, chunking, retries, and idempotency.                                                  | Broker and provider mocks prove task decisions without external services.                                   |
| UT-04       | Use fake LangChain models and retrievers plus deterministic LangGraph runs for tools, citations, checkpoints, and abstention.   | Tests are deterministic and contain no live AI call.                                                        |
| UT-05       | Unit-test Langfuse redaction, disabled telemetry, trace metadata, and bounded queues.                                           | Restricted values never leave the redaction boundary.                                                       |
| IT-01       | Run backend integration tests against real PostgreSQL and migrations.                                                           | Constraints, rollback, locking, owner scope, and outbox commit pass.                                        |
| IT-02       | Run task integration tests with real Redis, a dispatcher, and real Celery workers.                                              | Redelivery, retry, restart, and outbox replay create no duplicate effect. Eager mode alone is insufficient. |
| IT-03       | Run hybrid retrieval integration tests against real PostgreSQL FTS and pgvector.                                                | Owner filters, RRF, active versions, deletion, reindexing, recall, and citation validation pass.            |
| IT-04       | Run LangChain read-only tools against the approved test database views.                                                         | Write attempts, arbitrary SQL, and cross-user retrieval fail.                                               |
| IT-05       | Run Langfuse contract and outage tests against an approved test endpoint.                                                       | Trace metadata is correct. Restricted content is absent. Core finance survives an outage.                   |
| IT-06       | Use fake model adapters in the normal CI suite and run separate local-model smoke tests.                                    | Live model tests are bounded, use synthetic data, and make no unapproved external call.                     |
| IT-07       | Isolate each integration test by user, schema or database, queue, and trace project.                                            | Parallel tests have no shared financial rows, tasks, vectors, or traces.                                    |
| UT-06       | Unit-test conversation states, missing-field questions, draft versions, confirmation binding, and redaction.                    | Invalid transitions and changed drafts cannot submit.                                                       |
| IT-08       | Run end-to-end text and simulated finalized voice events through the AI service and FastAPI.                                    | Only exact on-screen confirmation posts. Replay creates no duplicate.                                       |
| IT-09       | Test speech timeout, bad transcript, denied microphone, WebRTC interruption, reconnect, and raw-audio deletion.                 | Text fallback works. Interruption and spoken confirmation alone create no posting.                          |
| IT-10       | Run Flutter API contract tests before each mobile release.                                                                      | Later mobile flows use the same validation and confirmation contract.                                       |
| UT-07       | Property-test multi-currency lines, non-negative sides, balanced postings, reversals, residuals, and display-currency changes.  | Generated cases preserve ledger balance and original FX evidence.                                           |
| UT-08       | Unit-test RRF, query filters, LangGraph transitions, SSE resume, and voice-control event handling.                              | Raw-score comparison, stale resume, and partial-transcript confirmation fail.                               |
| IT-11       | Run document tests against real SeaweedFS and PostgreSQL.                                                                       | Lifecycle states, signatures, checksums, OCR failure, deletion, orphan detection, and reconciliation pass.  |
| IT-12       | Test outbox dispatch crashes, Redis redelivery, worker leases, uncertain external effects, and safe replay.                     | At-least-once delivery creates no duplicate durable effect or silent loss.                                  |
| IT-13       | Test LangGraph checkpoints across process restart, stale tabs, deletion, and unauthorized resume.                               | Only the owner can resume the current graph and draft version.                                              |
| IT-14       | Run browser WebRTC tests for DataChannel control, WebSocket fallback, barge-in, handoff, and network loss.                      | Audio stops safely, one active session remains, and no voice-only posting occurs.                           |
| IT-15       | Deploy the release with Docker Compose on a clean supported host.                                                               | Networks, volumes, secrets, roles, migrations, health checks, and least privilege pass.                     |
| IT-16       | Run a coordinated PostgreSQL and SeaweedFS backup and clean-host restore.                                                       | The manifest, ledger, objects, checksums, RPO, RTO, and index rebuild checks pass.                          |
| IT-17       | Test one Beat process, concurrent scans, downtime, and repeated logical occurrences.                                            | Each logical occurrence creates one durable job, independent of missed ticks.                               |
| IT-18       | Test TanStack Query, Zustand, URL state, SSE invalidation, logout, and forbidden optimistic finance.                            | No false financial result, persisted financial cache, or surviving private stream remains.                  |
| IT-19       | Test OpenAPI generation, decimal-string money, idempotency hashes, If-Match, stable cursors, and timeout recovery.              | Changed-key reuse and stale writes fail. Same-request retry returns one result.                             |
| IT-20       | Test provider registry denial, local-to-cloud fallback, service roles, session expiry, revocation, CSRF, and Origin checks.     | Unapproved providers and cross-service privilege escalation fail closed.                                    |
| UT-09       | Unit-test amortized, interest-only, and custom schedules, day counts, rounding, rate changes, and extra-payment recast choices. | Golden cases reconcile principal, interest, fees, term, and installment changes.                            |
| IT-21       | Run generation, embedding, and voice evaluation harnesses with versioned synthetic datasets.                                    | Reports record model, prompt, index, language, provider, privacy, latency, and cost configuration.          |
| IT-22       | Run the English voice and OCR corpus through approved local configurations and failure paths.                                              | Accents, amounts, currencies, noisy input, correction, unsupported language, and manual fallback pass.      |
| IT-23       | Test nightly off-site backup, 7/4/6 rotation, deletion-manifest retention, and restore filtering.                               | Deleted content does not reappear. The newest valid recovery point survives retention.                      |
| IT-24       | Test CSV and XLSX imports, hostile workbook content, PDF/TXT/JPEG/PNG/SVG routing, and SVG isolation.                          | No parser executes active content. Bad rows stay staged and original files remain available.                |
| IT-25       | Test Frankfurter get_rates metadata, manual overrides, stale responses, outage, and decimal conversion.                         | Rates retain evidence. Conversion uses application decimal arithmetic. Manual FX works during outage.       |
| IT-26       | Test browser push permission, payload redaction, token revocation, quiet hours, and deep links.                                 | Push payloads expose no sensitive values and notification actions create no financial effect.               |

### 14.3 Required Acceptance Scenarios

| **ID** | **Scenario**                                                                                             | **Expected result**                                                                                           |
|--------|----------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------|
| AT-01  | Post a same-currency expense.                                                                            | Cash falls and expense rises by the same amount.                                                              |
| AT-02  | Post a cross-currency expense with a manual rate.                                                        | Stored source values keep the rate, date, source, and author. The display value is computed from them.                                            |
| AT-03  | Transfer cash to savings.                                                                                | Net worth does not change. Income and expense do not change.                                                  |
| AT-04  | Pay a credit card after a charge.                                                                        | The charge is expense once. The payment is only a transfer.                                                   |
| AT-05  | Record a remittance with two currencies and two fees.                                                    | Both legs link. Fees are expense. Principal is not expense or income.                                         |
| AT-06  | Post a loan payment with principal and interest.                                                         | Debt falls by principal. Interest is expense. Cash falls by total.                                            |
| AT-07  | Import the same CSV twice.                                                                               | The second batch identifies duplicates and does not post them again.                                          |
| AT-08  | Run a monthly subscription across a short month.                                                         | The due date follows the defined recurrence rule and time zone.                                               |
| AT-09  | Open a report with one missing FX rate.                                                                  | The total is marked incomplete and names the affected currency.                                               |
| AT-10  | Ask AI for a monthly category total.                                                                     | The answer uses a deterministic result and links to its filters and records.                                  |
| AT-11  | Ask AI a question with no supporting data.                                                               | The answer states that evidence is not enough.                                                                |
| AT-12  | Place hostile instructions inside a document.                                                            | The instructions do not change access, tools, or output policy.                                               |
| AT-13  | Delete a source document.                                                                                | Its chunks and embeddings no longer appear in retrieval.                                                      |
| AT-14  | Retry a posting request with the same idempotency key.                                                   | The original result returns and no second posting appears.                                                    |
| AT-15  | Restore a coordinated production-like backup on a clean host.                                            | Ledger, objects, metadata, and checksums verify within the approved recovery plan. Indexes rebuild if needed. |
| AT-16  | Type a rough expense note with a missing account.                                                        | The AI asks for the account and creates no posting before confirmation.                                       |
| AT-17  | Speak an amount, correct the transcript, and confirm the changed draft on screen.                        | The final posting matches only the corrected and confirmed version.                                           |
| AT-18  | Ask the AI to add a transaction, then close the preview.                                                 | No financial entry is created.                                                                                |
| AT-19  | Confirm the same AI draft twice after a network retry.                                                   | The original result returns and only one posting exists.                                                      |
| AT-20  | Open planned cash left with a stale account balance.                                                     | The view marks the input as stale and gives no false affordability claim.                                     |
| AT-21  | Reverse a cross-currency posting after the market rate changes.                                          | The reversal uses original account, ledger, and FX values.                                                    |
| AT-22  | Attempt an unbalanced posting directly through the runtime database role.                                | PostgreSQL rejects it even if API validation is bypassed.                                                     |
| AT-23  | Fail OCR and indexing after a receipt becomes active.                                                    | The original remains available for authorized download and no draft posts.                                    |
| AT-24  | Delete a cited document and repeat the deletion job.                                                     | Retrieval and new citations stop. Past citations show unavailable evidence. Object deletion is idempotent.    |
| AT-25  | Crash the dispatcher after Redis publication but before dispatch marking.                                | Replay can publish again, but the worker creates one durable effect.                                          |
| AT-26  | Stop Beat across several ticks and then run concurrent catch-up scans.                                   | One job exists per logical occurrence, not per missed tick.                                                   |
| AT-27  | Build a new hybrid index version and fail its validation.                                                | The old active version continues to serve. The failed version is not searchable.                              |
| AT-28  | Interrupt spoken AI output during a financial preview and say yes without using the screen.              | Audio stops and no financial entry is created.                                                                |
| AT-29  | Confirm a draft in two tabs after one tab changes the transcript.                                        | Only the current exact draft can be confirmed. The stale tab fails.                                           |
| AT-30  | Reuse one idempotency key with a changed request body.                                                   | The request fails and the original result remains unchanged.                                                  |
| AT-31  | Restore a backup with one missing document object.                                                       | The object is reported missing. The related ledger entries remain intact.                                     |
| AT-32  | Log out while SSE and WebRTC sessions are active.                                                        | Streams close, private state clears, and old real-time events cannot update the screen.                       |
| AT-33  | Make an approved local model unavailable while an unapproved cloud model is configured.                  | No cloud call occurs. The app fails safely or uses an approved fallback only.                                 |
| AT-34  | Change the display currency after posting.                                                               | No posting, journal line, original value, or stored FX metadata changes.                                      |
| AT-35  | Retry an upload deletion after the object is already absent.                                             | The job finishes idempotently and retrieval stays excluded.                                                   |
| AT-36  | Start setup without a stated primary display currency.                                                   | Setup asks the user to select one and does not guess a default.                                               |
| AT-37  | Enable another ISO 4217 currency and enter a manual FX rate while the automatic provider is unavailable. | The entry works with valid evidence and keeps original and converted values.                                  |
| AT-38  | Run local generation, embeddings, and OCR while inspecting outbound requests.                            | No private AI content goes to an external endpoint. An outage creates no automatic cloud fallback.             |
| AT-39  | Change the embedding model or vector dimensions.                                                         | A new index version is built and validated. Old and new vectors are not mixed.                                |
| AT-40  | Use voice or OCR input outside the approved language corpus.                                             | The app states the limit and offers manual correction or entry without claiming support.                      |
| AT-41  | Create a reducing-balance amortized loan and post an installment.                                        | Planned principal and interest match the golden case. Posted principal reduces debt.                          |
| AT-42  | Create an interest-only loan and then record a principal payment.                                        | Interest and principal remain separate. Principal is not expense.                                             |
| AT-43  | Enter an irregular custom lender schedule.                                                               | Every installment is editable and no standard formula is guessed.                                             |
| AT-44  | Make an extra loan payment.                                                                              | The user chooses reduced term or reduced future installments before recalculation.                            |
| AT-45  | Run backup retention across daily, weekly, and monthly boundaries.                                       | The job keeps 7 daily, 4 weekly, and 6 monthly generations as approved.                                       |
| AT-46  | Delete content, run retention, and restore an older backup that contains it.                             | The deletion manifest prevents the deleted content from becoming available again.                             |
| AT-47  | Run the reference workload on the 4-core, 16 GB SSD baseline.                                            | The report records the environment and passes or excepts every performance target.                            |
| AT-48  | Import an XLSX workbook with formulas, an external link, duplicate rows, and invalid dates.             | No active content executes. Valid rows remain staged, duplicates are flagged, and bad dates need correction. |
| AT-49  | Process PDF, TXT, JPEG, PNG, and SVG samples through the document pipeline.                             | Each uses its approved route. SVG active content does not execute and OCR values remain drafts.              |
| AT-50  | Disable Frankfurter and enter a manual cross-currency transaction.                                      | Manual entry works. Automatic-rate failure creates no guessed value or posting blocker.                      |
| AT-51  | Receive a browser push for a completed import and open its action.                                      | The payload has no sensitive financial values. The action opens an authenticated view and posts nothing.     |
| AT-52  | Make the local generation model unavailable while a cloud model is configured but not approved.         | AI fails safely. No cloud call occurs and manual finance remains available.                                  |

### 14.4 Test Data Rules

- Use synthetic data in shared development and test systems.

- Do not copy production financial content into lower environments without approval and protection.

- Keep fixed cases for currency precision, leap days, month ends, reversals, and rounding residuals.

- Version the AI evaluation set with the model, prompt, tools, and embedding configuration.

## 15. Analytics and Observability

### 15.1 Product Events

Use privacy-safe events for account creation, transaction posting, import completion, reconciliation, report use, AI answer feedback, export, and deletion. Do not include amounts, payees, document text, or full queries in analytics.

### 15.2 Technical Telemetry

| **Signal** | **Required data**                                                               | **Sensitive data rule**                                                |
|------------|---------------------------------------------------------------------------------|------------------------------------------------------------------------|
| Metrics    | Latency, error rate, saturation, queue depth, job age, database health          | No financial values or private labels.                                 |
| Logs       | Correlation ID, route, module, result, safe error code                          | Redact tokens, content, and personal data.                             |
| Traces     | API, database, queue, provider timing                                           | Disable raw statement and payload capture.                             |
| Security   | Sign-in, denied access, rate limit, admin and export actions                    | Restrict access and set retention.                                     |
| AI         | Langfuse trace, model version, latency, tokens, retrieval count, citation check | Redact prompts and outputs. Do not log raw private content by default. |

### 15.3 Alerts

- Alert on failed ledger invariant checks, high error rates, stalled jobs, failed backups, and abnormal access.

- Alert on embedding lag, source-version mismatch, object checksum failure, missing objects, orphan objects, and stale uploads.

- Give each alert an owner, severity, runbook, and safe notification payload.

## 16. Risks and Dependencies

| **Risk or dependency**                | **Effect**                                            | **Control**                                                                                                            |
|---------------------------------------|-------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------|
| Wrong FX data                         | False balances and reports                            | Store source and date. Validate values. Show stale and missing states.                                                 |
| Duplicate imports                     | Inflated activity and wrong balances                  | Checksums, source references, duplicate review, idempotent commit.                                                     |
| Ledger inconsistency                  | Untrusted financial position                          | Balanced entries, ACID posting, constraints, reconciliation, invariant jobs.                                           |
| AI data leak                          | Private financial exposure                            | Owner filters, read-only tools, gateway redaction, provider review, isolation tests.                                   |
| AI invented answer                    | Bad financial decisions                               | Deterministic tools, citations, no-evidence responses, evaluation gates.                                               |
| Provider outage                       | Delayed rates, notices, or AI                         | Timeouts, bounded retries, safe degradation, core features stay available.                                             |
| File-borne attack                     | Code execution or data loss                           | Type and size checks, malware control, isolated parsing, safe download headers.                                        |
| Bad migration                         | Data loss or failed deploy                            | Backups, staged migration, expand-and-contract where needed, restore drill.                                            |
| Unbounded jobs                        | Slow database and user requests                       | Queues, concurrency limits, cancellation, query and payload limits.                                                    |
| Unknown legal duties                  | Launch or provider blockage                           | Review the actual deployment country, data regions, and legal duties before provider activation or localized features. |
| Early service split                   | More failure modes and operating cost                 | Start with a modular monolith. Split only from measured need.                                                          |
| Redis loss or redelivery              | Repeated or missing background work                   | Durable outbox, idempotent tasks, replay tests, and durable failure records.                                           |
| Celery worker bypass                  | Two financial write paths and inconsistent rules      | Workers return staging results. Only the FastAPI ledger command posts entries.                                         |
| LangChain upgrade                     | Broken retrieval or tool behavior                     | Pinned versions, module adapters, contract tests, and evaluation gates.                                                |
| Langfuse trace exposure               | Private prompts or documents leave the trust boundary | Redaction, sampling, retention limits, local access review, and operator-access control.                               |
| Speech recognition error              | Wrong amount, currency, date, or account              | Editable transcript, structured draft, field review, and exact-version confirmation.                                   |
| Autonomous AI posting                 | Unwanted financial records                            | No direct posting tool. FastAPI confirmation endpoint, idempotency, and audit tests.                                   |
| Voice-stack exposure              | Audio or transcript leaves the trust boundary         | Local processing, outbound-call tests, minimal retention, explicit exception approval, and text fallback.              |
| Local model capacity              | Poor AI latency or failed workloads                   | Measure model memory, concurrency, and latency. Require user approval for hardware changes or external AI.            |
| Active document content           | Parser exploit or external resource access            | Isolated XLSX parsing, SVG sanitization and rasterization, network denial, and safe failure.                          |
| Push-notification exposure        | Sensitive values visible on a locked device           | Generic payloads, opaque references, per-device revocation, and authenticated detail views.                           |
| Mobile permission or offline conflict | Capture failure or conflicting records                | Clear permissions, manual fallback, and approved offline rules before mobile build.                                    |
| Cross-currency journal error          | False account and ledger balances                     | Database balance enforcement, dual-currency lines, original-value reversals, property tests.                           |
| Object and metadata divergence        | Missing evidence or orphan storage                    | Lifecycle states, checksums, object inventory, reconciliation, coordinated restore.                                    |
| Stale retrieval index                 | Deleted or old content returns                        | Active versions, index activation checks, citation validation, deletion-first flow.                                    |
| Duplicate task publication            | Repeated external or internal work                    | At-least-once design, worker idempotency, leases, durable results, uncertain-state review.                             |
| Voice-only confirmation               | Unwanted financial posting                            | Finalized events, on-screen exact-version confirmation, interruption and two-tab tests.                                |
| Single-host loss                      | Service interruption or total local data loss         | Encrypted off-site backup, separate keys, clean-host restore drill, honest availability wording.                       |
| Stale frontend state                  | False balance or duplicate confirmation               | TanStack Query refresh, no optimistic finance, record versions, idempotency, logout cleanup.                           |
| Unapproved provider fallback          | Private data crosses a boundary                       | Provider registry, purpose and data-class checks, fail-closed fallback tests.                                          |

## 17. Open Decisions

The items below are exact local-model, region, sizing, or later-scope decisions. Resolve each item before its affected feature or release gate. The user owns the document and has approved the core architecture and working baselines.

| **Decision**                    | **Unknown**                                                                                              | **Effect**                                                                 |
|---------------------------------|----------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------|
| Generation and embedding models | Exact local models, versions, quantization, dimensions, context, resource needs, and cost after evaluation | AI feature implementation and quality gates                                |
| Realtime voice stack            | Exact local models or components, transport support, resource needs, and cost after proof of concept    | Live-voice implementation and release                                      |
| Tax needs                       | Required categories, reports, and jurisdictions                                                          | Later tax-export scope                                                     |
| Exact data-residence regions    | Actual deployment, any approved external service, and backup regions                                     | Service activation and legal or privacy review                             |
| Off-site backup service         | Exact S3-compatible service, account, region, and cost                                                   | Recovery implementation. Nightly schedule and 7/4/6 retention are decided. |
| Queue sizing                    | Worker counts, concurrency, lease durations, and Redis result retention                                  | Final tuned performance and recovery configuration                         |
| Delivery estimates              | Actual dates, effort, model and infrastructure budget, and any additional support staffing               | Release planning after design and local-model tests                        |
| Bank feeds                      | Target institutions, countries, and provider                                                             | Later integration plan                                                     |
| Mobile offline scope            | Offline drafts, stored records, synchronization, and conflict rules                                      | Flutter storage and sync design                                            |

## 18. Release Acceptance

R1 is ready only when the checks below pass. Any exception needs an owner, reason, risk, and expiry date.

- The product owner approves the R1 baseline and open decisions that block build.

- All Must requirements have passing acceptance tests.

- The ledger, transfer, loan, remittance, and FX invariants pass generated test cases.

- Dashboard and report totals reconcile to source postings.

- Duplicate imports and request retries cannot double-post data.

- Owner isolation, session, file-upload, and administrative security tests pass.

- AI financial figures cite deterministic results or source records.

- AI no-evidence, prompt-injection, deletion, and cross-user tests pass.

- Backup and restore meet the approved recovery targets.

- Performance meets approved targets at the reference workload.

- The accessibility audit has no open critical barrier.

- Runbooks cover deployment, rollback, provider outage, backup, restore, and security events.

- No open critical defect or security issue remains.

- Export and deletion workflows pass on production-like data.

- Unit and integration gates pass for React, Python, PostgreSQL, Redis, Celery, LangChain, pgvector, and Langfuse.

- Redis redelivery, worker restart, outbox replay, and Langfuse outage tests pass.

- No Celery worker can bypass the FastAPI ledger command.

- No AI text, voice, or document flow can post without explicit confirmation of the exact draft version.

- Voice permission, transcript correction, speech outage, audio deletion, and text fallback tests pass.

- The Today view, guided setup, review inbox, recurring income and bills, planned cash left, and receipt capture pass user acceptance tests.

- The database rejects unbalanced and negative journal lines. Cross-currency reversals reuse original values and FX evidence.

- SeaweedFS lifecycle, checksum, reconciliation, OCR-failure, private download, and idempotent deletion tests pass.

- A coordinated clean-host restore verifies PostgreSQL and SeaweedFS within the approved RPO and RTO.

- Outbox crash, Redis redelivery, worker lease, uncertain-side-effect, and safe-replay tests pass.

- Exactly one normal Beat process runs. Downtime catch-up creates one job per logical occurrence.

- Hybrid FTS, pgvector, RRF, active-index, citation, deletion, and recall tests pass on the versioned evaluation set.

- LangGraph restart, interrupt, resume, stale draft, owner isolation, and checkpoint deletion tests pass.

- WebRTC interruption, DataChannel control, WebSocket fallback, reconnect, handoff, and text fallback tests pass.

- Spoken confirmation alone and partial transcripts create no posting. On-screen confirmation binds to the exact draft.

- OpenAPI generation, decimal-string money, idempotency request hashes, optimistic concurrency, and timeout recovery tests pass.

- No optimistic financial update or persisted financial Query cache exists. Logout closes streams and clears private state.

- Docker Compose clean-host deployment, persistent volumes, protected secrets, network boundaries, migrations, and health checks pass.

- Separate runtime database roles pass least-privilege tests. No runtime role is a PostgreSQL superuser.

- Provider registry, local-to-cloud fallback denial, session expiry, revocation, CSRF, Origin, and audit append-only tests pass.

- Performance reports name reference hardware and background load. Hybrid search, SSE, and WebRTC budgets are measured and approved.

- Exact local generation, embedding, and voice configurations, off-site backup service and region, and other affected R1 blockers in Section 17 are resolved or explicitly excepted by the user.

- Local generation and embedding models pass evaluation and are registered before private AI processing starts. No unapproved external AI call occurs.

- The local realtime voice stack passes its proof of concept and is registered before live voice uses private content.

- The English UI, voice, and OCR evaluation corpus passes on the approved local configurations. No unevaluated language or code-switching claim remains.

- CSV and XLSX import tests pass. PDF, TXT, JPEG, PNG, and SVG processing passes active-content and failure tests.

- Frankfurter rate metadata, outage, manual-FX, and decimal-conversion tests pass.

- Browser push permission, redaction, revocation, quiet-hour, and safe deep-link tests pass.

- Amortized, interest-only, and custom loan schedules pass golden cases, extra-payment choices, and statement reconciliation tests.

- Nightly off-site S3-compatible backup, 7/4/6 retention, deletion-manifest filtering, and quarterly restore drills pass.

- Performance evidence uses the 4-core, 16 GB SSD baseline or an approved equivalent with its environment recorded.

- No launch date or delivery estimate is used to bypass a release gate.

### Post-Release Review

Review failed imports, reconciliation differences, missing rates, AI and voice feedback, retrieval quality, slow queries, job failures, object mismatches, and restore results. Use these findings to order Later features. Do not add scope before the ledger and access controls are stable.

## Appendix A. Glossary

| **Item**           | **Definition**                                                                                               |
|--------------------|--------------------------------------------------------------------------------------------------------------|
| ACID               | Database properties that protect atomic, consistent, isolated, and durable work.                             |
| AI gateway         | The controlled backend path for model calls, limits, redaction, and provider telemetry.                      |
| Display currency   | The currency used to present combined values. It does not replace source currency.                           |
| Embedding          | A numeric vector used to find related text.                                                                  |
| FX                 | Foreign exchange. In this document, the conversion from one currency to another.                             |
| Idempotent         | A repeated request has the same effect as one request.                                                       |
| Journal line       | One account-side value in a balanced posting.                                                                |
| Ledger             | The source of posted financial truth.                                                                        |
| MFA                | Multi-factor authentication.                                                                                 |
| Net worth          | Assets minus liabilities in the stated display currency and FX basis.                                        |
| pgvector           | PostgreSQL support for vector storage and similarity search.                                                 |
| Posting            | A financial event with balanced journal lines.                                                               |
| R1                 | The proposed first release.                                                                                  |
| RAG                | Retrieval-augmented generation. A model answers with retrieved source content.                               |
| Reconciliation     | A check that account records match a source statement.                                                       |
| Reversal           | A linked posting that cancels the effect of an earlier posting.                                              |
| Stale rate         | A rate older than the approved freshness rule.                                                               |
| STE                | Simplified Technical English. This draft uses short, direct, and consistent wording.                         |
| Celery             | A Python task system used for background jobs.                                                               |
| LangChain          | The AI orchestration framework used for retrieval, models, and tools.                                        |
| Langfuse           | The AI observability and evaluation service used for traces and feedback.                                    |
| Outbox             | A durable database record used to publish a job after a commit.                                              |
| Redis              | The Celery broker and short-lived result store. It is not the financial source of truth.                     |
| Draft              | A structured proposed action that has no financial effect until the user confirms it.                        |
| Flutter            | The framework selected for later iOS and Android applications.                                               |
| Planned cash left  | Selected cash plus confirmed expected income minus known commitments. It is not a guarantee.                 |
| Review inbox       | The list of records that need classification, duplicate review, or other user action.                        |
| STT                | Speech-to-text. It converts voice input into an editable transcript.                                         |
| TTS                | Text-to-speech. It speaks a text reply to the user.                                                          |
| BM25               | A keyword-ranking method. PostgreSQL native text ranking is not true BM25. True BM25 is not required for R1. |
| Celery Beat        | The scheduler trigger process. One normal instance runs. PostgreSQL owns user schedules and occurrences.     |
| DataChannel        | A WebRTC channel used for structured voice control events.                                                   |
| Docker Compose     | The selected tool for running the single-host service topology.                                              |
| FastAPI            | The Python financial API and the only financial write path.                                                  |
| HNSW               | The pgvector index type selected for approximate semantic search.                                            |
| Hybrid retrieval   | Keyword and semantic candidate retrieval combined by rank.                                                   |
| LangGraph          | The framework for stateful AI graphs, checkpoints, interrupts, resume, and human review.                     |
| Ledger currency    | The fixed currency in which one posting must balance.                                                        |
| Logical occurrence | One planned schedule event with a unique key, independent of scheduler ticks.                                |
| RPO                | Recovery point objective. The proposed R1 target is 24 hours, subject to a restore drill.                    |
| RRF                | Reciprocal Rank Fusion. It combines ranks without comparing unrelated raw scores.                            |
| RTO                | Recovery time objective. The proposed R1 target is 4 hours after recovery inputs are available.              |
| SeaweedFS          | The selected private S3-compatible object store for original files and exports.                              |
| SSE                | Server-Sent Events. It carries text AI tokens and run status.                                                |
| TanStack Query     | The frontend library that owns server data, invalidation, and refetch.                                       |
| WebRTC             | The browser transport selected for live two-way audio.                                                       |
| Zustand            | The frontend store for temporary UI and real-time state, not financial truth.                                |
| Amortized loan     | A loan whose installments reduce principal and include interest under a stated schedule method.              |
| Custom schedule    | A user-entered or imported schedule used when standard formulas do not match the loan.                       |
| Deletion manifest  | Minimal retained deletion evidence used to stop deleted content from returning during backup restore.        |
| Interest-only loan | A loan whose scheduled installments cover interest while principal is paid separately.                       |
| ISO 3166           | The standard country-code set used for country fields.                                                       |
| ISO 4217           | The standard currency-code set used for user-enabled currencies.                                             |
| Proof of concept   | A bounded implementation test used to measure provider fit before selection.                                 |
| Frankfurter MCP    | The selected optional external service for dated FX reference rates.                                             |
| MCP              | Model Context Protocol. A standard interface used here to obtain FX reference rates.                               |
| PaddleOCR-VL     | The selected local OCR model family for document text and layout extraction.                                       |
| SVG              | Scalable Vector Graphics. R1 sanitizes and rasterizes it in isolation before OCR.                                  |
| Web Push         | The browser push mechanism used after explicit user permission.                                                    |
| XLSX             | The supported Excel workbook import format. Active content is never executed.                                      |
| 7/4/6 retention  | The backup policy that keeps 7 daily, 4 weekly, and 6 monthly recovery generations. |
