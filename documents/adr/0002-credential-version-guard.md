# ADR 0002: Refuse a sign-in or step-up that checked credentials a change has replaced

| **Item** | **Value**                                                                    |
|----------|------------------------------------------------------------------------------|
| Status   | Accepted                                                                     |
| Date     | 11 December 2026                                                             |
| Decided  | The architect, during M0 (AD-35). The owner can override it.                 |
| Rules    | SR-08 (definer functions), SR-32 (step-up), SEC-05 (revoke on change), ACC-02 |

## Context

Sign-in reads the owner's credentials (`identity.signin_lookup`). It checks the password and the second factor in the API, where Argon2 takes a noticeable time and no lock is held. Only then does it call `identity.open_session`. Migration 0003 re-checked only the TOTP step (or that the recovery code was unused) at that point. Step-up has the same shape: it reads the credentials, checks them outside any transaction, then writes `step_up_at`.

A sign-in or step-up that straddled a credential change (new password, new recovery codes, or a new TOTP secret) could therefore succeed with the old credentials after the change had committed and revoked the other sessions. The attacker needs the old password and a valid second factor, but the new session would survive the "revoke other sessions" that SEC-05 promises. It surfaced while building sign-in (Task 18), and the controller made the fix required.

## Decision

1. `identity.owners.version` is the credential version. Every credential change increments it in the transaction that changes the credential (`bump_version` in `modules/identity/repository.py`, called through `_end_other_sessions` by `change_password`, `regenerate_recovery_codes` and `confirm_totp_enrolment` in `commands.py`).
2. `identity.signin_lookup` returns `version` with the credentials. `identity.open_session` takes it back as `p_expected_version` (a positive integer, else SQLSTATE `22023`). Right after it locks the owner row (`FOR UPDATE`, which waits for a change in flight and then sees the committed row), it raises SQLSTATE `KP003` (`credentials_changed`) when the version differs. Nothing is written: no session, no used TOTP step, no burnt recovery code. The API maps `KP001`, `KP002` and `KP003` to the one error `Sign-in failed.` (`SignInRefused` in `modules/identity/errors.py`) and records the failure. Migration: `backend/alembic/versions/0004_credential_version.py`.
3. Step-up reads the version with the owner's credentials (`own_credentials`). It writes through `advance_totp_step`, one `UPDATE` whose `WHERE` holds `version = :expected` and `totp_last_step < :step`. A stale version updates no row, and the command gives the same `401` as a wrong code. This path is a plain `UPDATE`, so it uses a predicate and raises no SQLSTATE.
4. Lock order is the owner row first, then the session rows. `open_session` locks the owner first. A credential change calls `lock_owner` and then `lock_live_session`. `revoke_sessions` takes the owner lock itself. `resolve_session` runs in its own short transaction. No transaction holds a session lock and then waits for the owner lock, so two of them cannot deadlock (`40P01`). Argon2 never runs inside a transaction.

## Consequences

- Migration 0004 is forward-only. It drops and creates both functions, because a function's result type and argument list cannot change in place, and the old 12-argument `open_session` would stay callable if it were not dropped. It repeats the 0003 pattern: `SET search_path = pg_catalog, pg_temp`, `REVOKE EXECUTE ... FROM PUBLIC`, and `GRANT EXECUTE ... TO kanakku_api` only.
- Every new credential change MUST lock the owner row first and call `bump_version` in the same transaction. A change that forgets it reopens the race.
- A bump also fails a sign-in whose own credential did not change (for example, recovery codes regenerated while the password was being checked). The cost is one rare spurious `401` and a retry.
- Tests: `test_a_sign_in_that_straddles_a_credential_change_fails` (`backend/tests/integration/identity/test_credentials.py`), `test_a_step_up_that_straddles_a_credential_change_fails` (`test_sessions.py`), and the signature and privilege pins in `test_identity_schema.py`.

## Options considered

| Option | Why not |
|--------|---------|
| Hold the owner row lock while Argon2 runs | A row lock for the whole Argon2 check of every attempt lets a guesser block credential changes, and holds a pooled connection for the whole check. |
| Verify the password again inside `open_session` | Argon2 runs in the API, not in the database. |
| Compare the password hash and the TOTP ciphertext instead of a number | It passes secrets as arguments, needs one argument for each credential, and misses recovery-code changes, which live in another table. One number covers every change. |
| Compare `sessions.created_at` with a "credentials changed at" time | It needs a second column and a clock comparison. It also does not stop the side effects of the late sign-in (a burnt TOTP step or recovery code). |
| Accept the race | The review required the fix: the new session survives a revocation that the owner ordered. |
