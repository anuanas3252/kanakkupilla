# ADR 0005: Each job and each direct caller owns its correlation ID context

| **Item** | **Value**                                                                 |
|----------|---------------------------------------------------------------------------|
| Status   | Accepted                                                                  |
| Date     | 11 December 2026                                                          |
| Decided  | The architect, during M0 (AD-38). The owner can override it.              |
| Rules    | AD-18 (correlation ID), SR-20 (logs), AUD-01 (audit), JOB-05 (workers)    |

## Context

`current_correlation_id()` (`backend/src/kanakku/platform/telemetry/correlation.py`) returns the correlation ID of the current context. If none is set, it generates one and stores it in the caller's context, with no token and no reset. That is on purpose: one CLI run, or one job, shares one ID. The HTTP path is safe, because `CorrelationMiddleware` sets the ID with a token and resets it in `finally`.

The audit writer (`platform/audit/writer.py`) and the identity commands (`sign_in`, `step_up`, `confirm_totp_enrolment` in `modules/identity/commands.py`) read the ID and store it in audit rows and in the arguments of the definer functions. The log formatter lets the ID of the context win over an explicit `kp_correlation_id` extra (`platform/telemetry/logging.py`, tested in `tests/unit/platform/test_logging.py`).

So a caller that lives longer than one task and runs a command outside a request keeps the first ID it generated for its whole life. Every later audit row then carries the wrong ID. In logs this is noise. In audit rows it breaks the link between an event and the request or job that caused it.

Task 36 found this in the tests. Two integration tests called commands on the main thread of a pytest-xdist worker. The generated ID stayed in that worker's context, and four unit tests that ran later in the same worker read it and failed. No production code was wrong, because M0 has no job entry point yet.

## Decision

1. **Job entry points.** Every entry point that runs work outside a request MUST set the correlation ID at the start of each task and reset it at the end, with the token from `correlation_id_var.set(...)` and `reset(token)` in a `finally`. This covers the Celery task wrapper, the dispatcher loop (for each event and job it handles), the outbox fan-out, and the beat scan. The ID comes from the job row (`ops.jobs.correlation_id`, ARCHITECTURE 7.5) when there is one. A job without one gets a new ID, set the same way. One helper should hold the pattern, so that no entry point repeats it. None of these entry points exists in M0, so this rule binds the milestone that adds each one.
2. **Direct callers.** Code that calls a command outside a request and outside a job runs it in its own context: `contextvars.copy_context().run(...)`. In M0 that means `run_cli` in `backend/tests/integration/cli/conftest.py` and the `totp` case of `change_credential` in `backend/tests/integration/identity/test_credentials.py`. The real CLI is one process for one command, so it needs no copy.
3. **Test guard.** The autouse fixture `process_state_is_unchanged` (`backend/tests/conftest.py`) takes a snapshot before each test and compares it afterwards (`snapshot_state`, `describe_changes` and `restore_state` in `backend/tests/logging_state.py`). The snapshot holds the root logger, the `kanakku*` and `uvicorn*` loggers (handlers, level, propagation, `disabled`), `logging.disable`, and the correlation ID of the context. A test that leaves any of them changed fails at teardown with a message that names the change. The guard restores the state first, so one leak fails one test and not the tests after it. `backend/tests/tooling/test_process_state_guard.py` tests the guard, and it runs in `make test-unit`.

## Consequences

- A test that calls a command or `current_correlation_id()` in its own body now errors until it uses `copy_context().run`. The message says so.
- The guard does not watch third-party loggers. A library sets its logger once, when it is first imported, and that is not state that a test leaves behind. It also does not check state that a module-scoped or session-scoped fixture leaves behind.
- Open: the formatter rule. Today the context ID wins over an explicit extra. In production the context ID is `None` outside `CorrelationMiddleware`, because uvicorn runs each request in its own task context. Decide the rule in the milestone that adds the first job entry point (M2).
- Audit rows written by a job carry the job's ID only if its wrapper follows decision 1. Its tests must check the audit row, not only the log line.

## Options considered

| Option | Why not |
|--------|---------|
| `current_correlation_id()` generates an ID without storing it | A command calls it several times. The log line, the audit row and the definer function argument of one command would get different IDs. |
| Reset the context in a fixture after every test | It hides the test that leaks. The guard fails that test and restores the state only to protect the next ones. |
| Run every test in a copy of the context through a pytest hook | It hides the same leak, and it does nothing for a job wrapper in production, where the same mistake corrupts audit rows. |
| Pass the ID to every command and to the audit writer as an argument | It changes every command signature. The request path already uses the context variable, and the two ways would drift apart. |
| Let the formatter prefer an explicit `kp_correlation_id` extra now | It treats the symptom in log lines only. Audit rows read the context variable, so they would stay wrong. The formatter rule stays open (see Consequences). |
