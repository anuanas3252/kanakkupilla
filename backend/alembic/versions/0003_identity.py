"""Identity: the owner, recovery codes, sessions, TOTP enrolments, the sign-in log, and
the SECURITY DEFINER sign-in functions (ARCHITECTURE 11.2; SR-01, SR-02, SR-08, SR-12).

Revision ID: 0003
Revises: 0002

Tables
------
- `identity.owners`: the single owner. The unique index on `(true)` allows one row.
  The login is stored lowercase. `totp_secret_ct` is the TOTP secret sealed with the
  app key; `totp_last_step` is the last TOTP step used, so a code works once.
- `identity.recovery_codes`, `identity.sessions`, `identity.totp_enrolments`: owned
  rows, deleted with their owner (ON DELETE CASCADE). A session stores only the
  SHA-256 of its token (32 bytes); a recovery code only its Argon2id hash.
- `identity.signin_attempts`: the sign-in log the throttle counts. It has no owner,
  because it records attempts before any owner is known, whatever login was typed. It
  stores the SHA-256 of the typed login, never the text. No runtime role has a grant
  on it, so it has no RLS and is listed in `NON_OWNED_TABLES`.

The four owned tables get forced owner RLS through `apply_owner_rls`, the one source
of the policy SQL (ruling R-RLS); `identity.owners` uses its `id` column.

Grants to kanakku_api
---------------------
It reads its owner's rows under RLS and changes only the columns that later commands
change: the password, the TOTP secret, step and version (credential changes), a
recovery code's `used_at`, new and deleted recovery codes (regeneration), a session's
`revoked_at` and `step_up_at`, and TOTP enrolments. It cannot insert a session or
change a session's token, owner, or times: only `identity.open_session` creates one,
and only `identity.resolve_session` touches `last_seen_at`.

The definer functions
---------------------
Sign-in runs before any principal exists, so it needs rows that RLS hides. The six
functions below give exactly that access and nothing more. Each one:

- is SECURITY DEFINER, owned by kanakku_migrator, with
  `SET search_path = pg_catalog, pg_temp`. pg_catalog comes first, so every operator,
  type and function the body uses resolves there; PostgreSQL never looks up functions
  or operators in pg_temp, and pg_temp is last for relations and types. The body also
  names every function (`pg_catalog.`) and every table (`identity.`, `audit.`) in
  full, so a caller's search_path cannot change what it runs;
- checks every argument first and raises SQLSTATE 22023 with a fixed message that
  names the argument but never its value, so no token, hash or login reaches a log;
- is not STRICT, so a NULL argument reaches those checks instead of skipping the body;
- has EXECUTE revoked from PUBLIC and granted to kanakku_api only.

Owner scope. The functions are owned by the migrator, which has BYPASSRLS, so RLS and
its WITH CHECK do not apply inside them (Task 10 carry-in, which corrects ARCHITECTURE
7.8). Each function therefore decides owner scope itself, from
`NULLIF(current_setting('app.owner_id', true), '')::uuid`, the value the unit of work
sets from a `Principal` (SR-01) and the policy reads. Call it the scope; it is NULL
before sign-in. The reasoning for each function:

- `signin_lookup(p_login)`: pre-authentication; it has no owner argument. With no
  scope it returns the owner whose login equals `p_login`. Every other text, including
  a malformed or over-long login, takes the same single index lookup and returns no
  row, so an unknown login looks the same as any other miss; equal timing for the
  password check is the caller's job (DUMMY_HASH). With a scope it returns only the
  scoped owner, so a session can never read another owner's credentials.
- `signin_throttle_state(p_since)`: reads only the sign-in log, which has no owner
  data, and returns a count and a time. No owner check is needed. It counts failures
  only (`succeeded = false`), at or after `p_since`.
- `record_signin_failure(...)`: writes one row to the sign-in log (not for
  `throttled`, which must not count) and one audit row for the owner. With no scope,
  the audit owner is the single owner, if one exists (ruling T15: none, no audit
  row); should two owners ever exist it raises rather than guess. With a scope (a
  step-up), the scoped owner must exist, else it raises 42501. The audit actor is
  `system`: nobody has proved who acted, so the trail must not say the owner did.
- `signin_recovery_codes(p_owner_id)`: pre-authentication; the API calls it after the
  password matched, for that owner. It returns hashes of unused codes only. With a
  scope, `p_owner_id` must equal it, else 42501.
- `open_session(...)`: pre-authentication; the API calls it after the password and
  the second factor matched. With a scope, `p_owner_id` must equal it, else 42501. It
  locks the owner row first, so two sign-ins of one owner run one after the other.
  The TOTP step advances in one UPDATE whose WHERE holds `totp_last_step <
  p_totp_step`, so the replay check and the write are one atomic step; a concurrent
  sign-in waits on the row lock and then sees the new step (KP001). A recovery code is
  burnt only if it is unused AND belongs to `p_owner_id` (else KP002), and the
  revocation touches only `p_owner_id`'s sessions. The burn, the revocation, the
  session, the log row and the audit row are one statement, so they commit or roll
  back together.
- `resolve_session(p_token_hash, p_at, p_idle_seconds)`: pre-authentication; it turns
  the cookie's token hash into a session, and the caller then builds the principal.
  It updates and returns a session only if it is not revoked, `p_at` is before the
  absolute expiry, and `p_at` is before `last_seen_at` plus the idle time (both
  strict). With a scope it finds only the scoped owner's sessions.

What the functions cannot check: the password and the TOTP code. Argon2 and the TOTP
secret live in the API, so `signin_recovery_codes` and `open_session` trust kanakku_api
to call them only after the password (and, for `open_session`, the second factor)
matched. A holder of kanakku_api's database credentials could open a session; the
role's credentials are the boundary, as for every other API write.

Errors: KP001 `totp_replay` and KP002 `recovery_code_used` are the two expected
refusals; the API maps both to "Sign-in failed.". 22023 is a caller bug, 42501 a scope
mismatch, and P0003 (too_many_rows) the broken single-owner invariant.

Migrations are forward-only (ARCHITECTURE 7.9), so there is no downgrade.
"""

from typing import Final

from alembic import op

from kanakku.platform.db.migration_helpers import apply_owner_rls

revision: Final = "0003"
down_revision: Final = "0002"
branch_labels: Final = None
depends_on: Final = None

TABLES: Final[tuple[str, ...]] = (
    """
    CREATE TABLE identity.owners (
      id uuid PRIMARY KEY,
      login text NOT NULL UNIQUE CHECK (login = lower(login)),
      password_hash text NOT NULL,
      totp_secret_ct bytea NOT NULL,
      totp_last_step bigint NOT NULL DEFAULT 0,
      created_at timestamptz NOT NULL DEFAULT now(),
      version int NOT NULL DEFAULT 1
    )
    """,
    "CREATE UNIQUE INDEX owners_single_owner ON identity.owners ((true))",
    """
    CREATE TABLE identity.recovery_codes (
      id uuid PRIMARY KEY,
      owner_id uuid NOT NULL REFERENCES identity.owners (id) ON DELETE CASCADE,
      code_hash text NOT NULL,
      used_at timestamptz,
      created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX recovery_codes_owner_id_idx ON identity.recovery_codes (owner_id)",
    """
    CREATE TABLE identity.sessions (
      id uuid PRIMARY KEY,
      owner_id uuid NOT NULL REFERENCES identity.owners (id) ON DELETE CASCADE,
      token_hash bytea NOT NULL UNIQUE CHECK (octet_length(token_hash) = 32),
      created_at timestamptz NOT NULL,
      last_seen_at timestamptz NOT NULL,
      absolute_expires_at timestamptz NOT NULL,
      revoked_at timestamptz,
      step_up_at timestamptz,
      user_agent_class text NOT NULL
        CHECK (user_agent_class IN ('desktop', 'mobile', 'other'))
    )
    """,
    "CREATE INDEX sessions_owner_id_idx ON identity.sessions (owner_id)",
    """
    CREATE TABLE identity.totp_enrolments (
      id uuid PRIMARY KEY,
      owner_id uuid NOT NULL REFERENCES identity.owners (id) ON DELETE CASCADE,
      secret_ct bytea NOT NULL,
      expires_at timestamptz NOT NULL,
      consumed_at timestamptz
    )
    """,
    "CREATE INDEX totp_enrolments_owner_id_idx ON identity.totp_enrolments (owner_id)",
    # The last two checks hold what the functions rely on: a login hash is a SHA-256,
    # and only an `ok` row is a success, so the throttle never counts a success.
    """
    CREATE TABLE identity.signin_attempts (
      id uuid PRIMARY KEY,
      login_hash bytea NOT NULL CHECK (octet_length(login_hash) = 32),
      succeeded boolean NOT NULL,
      reason text NOT NULL
        CHECK (reason IN ('ok', 'bad_credentials', 'bad_code', 'stepup_failed')),
      at timestamptz NOT NULL,
      CONSTRAINT signin_attempts_succeeded_iff_ok CHECK (succeeded = (reason = 'ok'))
    )
    """,
    """
    CREATE INDEX signin_attempts_succeeded_at_idx
    ON identity.signin_attempts (succeeded, at)
    """,
)

TABLE_GRANTS: Final[tuple[str, ...]] = (
    """
    GRANT SELECT,
      UPDATE (password_hash, totp_secret_ct, totp_last_step, version)
    ON identity.owners TO kanakku_api
    """,
    """
    GRANT SELECT, INSERT, DELETE, UPDATE (used_at)
    ON identity.recovery_codes TO kanakku_api
    """,
    """
    GRANT SELECT, UPDATE (revoked_at, step_up_at)
    ON identity.sessions TO kanakku_api
    """,
    """
    GRANT SELECT, INSERT, UPDATE (consumed_at)
    ON identity.totp_enrolments TO kanakku_api
    """,
)

# Each function sets `search_path = pg_catalog, pg_temp`, the SR-08 rule that the guard
# `find_unsafe_definer_functions` checks (pg_temp last), and names everything in full.
FUNCTIONS: Final[tuple[str, ...]] = (
    r"""
    CREATE FUNCTION identity.signin_lookup(p_login text)
    RETURNS TABLE (
      owner_id uuid, password_hash text, totp_secret_ct bytea, totp_last_step bigint
    )
    LANGUAGE plpgsql STABLE SECURITY DEFINER
    SET search_path = pg_catalog, pg_temp
    AS $function$
    DECLARE
      v_scope uuid :=
        NULLIF(pg_catalog.current_setting('app.owner_id', true), '')::uuid;
    BEGIN
      IF p_login IS NULL THEN
        RAISE EXCEPTION 'p_login must not be null' USING ERRCODE = '22023';
      END IF;
      -- Any non-null text takes this one lookup. A miss returns no row, never an error.
      RETURN QUERY
        SELECT o.id, o.password_hash, o.totp_secret_ct, o.totp_last_step
        FROM identity.owners AS o
        WHERE o.login = p_login
          AND (v_scope IS NULL OR o.id = v_scope);
    END
    $function$
    """,
    r"""
    CREATE FUNCTION identity.signin_throttle_state(p_since timestamptz)
    RETURNS TABLE (failures int, last_failure_at timestamptz)
    LANGUAGE plpgsql STABLE SECURITY DEFINER
    SET search_path = pg_catalog, pg_temp
    AS $function$
    BEGIN
      IF p_since IS NULL OR NOT pg_catalog.isfinite(p_since) THEN
        RAISE EXCEPTION 'p_since must be a finite time' USING ERRCODE = '22023';
      END IF;
      RETURN QUERY
        SELECT pg_catalog.count(*)::int, pg_catalog.max(a.at)
        FROM identity.signin_attempts AS a
        WHERE a.succeeded = false AND a.at >= p_since;
    END
    $function$
    """,
    r"""
    CREATE FUNCTION identity.record_signin_failure(
      p_attempt_id uuid,
      p_login_hash bytea,
      p_reason text,
      p_at timestamptz,
      p_audit_id uuid,
      p_correlation_id text
    )
    RETURNS void
    LANGUAGE plpgsql VOLATILE SECURITY DEFINER
    SET search_path = pg_catalog, pg_temp
    AS $function$
    DECLARE
      v_scope uuid :=
        NULLIF(pg_catalog.current_setting('app.owner_id', true), '')::uuid;
      v_owner uuid;
    BEGIN
      IF p_attempt_id IS NULL THEN
        RAISE EXCEPTION 'p_attempt_id must not be null' USING ERRCODE = '22023';
      END IF;
      IF p_login_hash IS NULL OR pg_catalog.octet_length(p_login_hash) <> 32 THEN
        RAISE EXCEPTION 'p_login_hash must be 32 bytes' USING ERRCODE = '22023';
      END IF;
      IF p_reason IS NULL
        OR p_reason NOT IN ('bad_credentials', 'bad_code', 'stepup_failed', 'throttled')
      THEN
        RAISE EXCEPTION 'p_reason is not a failure reason' USING ERRCODE = '22023';
      END IF;
      IF p_at IS NULL OR NOT pg_catalog.isfinite(p_at) THEN
        RAISE EXCEPTION 'p_at must be a finite time' USING ERRCODE = '22023';
      END IF;
      IF p_audit_id IS NULL THEN
        RAISE EXCEPTION 'p_audit_id must not be null' USING ERRCODE = '22023';
      END IF;
      IF p_correlation_id IS NULL OR p_correlation_id !~ '^[0-9a-fA-F-]{36}$' THEN
        RAISE EXCEPTION 'p_correlation_id must be a correlation ID'
          USING ERRCODE = '22023';
      END IF;

      -- The owner to tell. Under a session it is the session's owner, who must exist.
      -- Before sign-in it is the single owner, or nobody yet; STRICT raises
      -- too_many_rows rather than pick one if the single-owner index were gone.
      IF v_scope IS NOT NULL THEN
        SELECT o.id INTO v_owner FROM identity.owners AS o WHERE o.id = v_scope;
        IF v_owner IS NULL THEN
          RAISE EXCEPTION 'owner scope mismatch' USING ERRCODE = '42501';
        END IF;
      ELSE
        BEGIN
          SELECT o.id INTO STRICT v_owner FROM identity.owners AS o;
        EXCEPTION
          WHEN no_data_found THEN
            v_owner := NULL;
        END;
      END IF;

      -- A throttled attempt is refused before any check, so it is audited but never
      -- counted: counting it would extend the lockout with every retry.
      IF p_reason <> 'throttled' THEN
        INSERT INTO identity.signin_attempts (id, login_hash, succeeded, reason, at)
        VALUES (p_attempt_id, p_login_hash, false, p_reason, p_at);
      END IF;

      IF v_owner IS NOT NULL THEN
        INSERT INTO audit.events (
          id, owner_id, actor, action, result, correlation_id, details
        )
        VALUES (
          p_audit_id,
          v_owner,
          'system',
          CASE p_reason
            WHEN 'stepup_failed' THEN 'auth.step_up'
            ELSE 'auth.signin'
          END,
          'failure',
          p_correlation_id,
          pg_catalog.jsonb_build_object('reason', p_reason)
        );
      END IF;
    END
    $function$
    """,
    r"""
    CREATE FUNCTION identity.signin_recovery_codes(p_owner_id uuid)
    RETURNS TABLE (code_id uuid, code_hash text)
    LANGUAGE plpgsql STABLE SECURITY DEFINER
    SET search_path = pg_catalog, pg_temp
    AS $function$
    DECLARE
      v_scope uuid :=
        NULLIF(pg_catalog.current_setting('app.owner_id', true), '')::uuid;
    BEGIN
      IF p_owner_id IS NULL THEN
        RAISE EXCEPTION 'p_owner_id must not be null' USING ERRCODE = '22023';
      END IF;
      IF v_scope IS NOT NULL AND v_scope <> p_owner_id THEN
        RAISE EXCEPTION 'owner scope mismatch' USING ERRCODE = '42501';
      END IF;
      RETURN QUERY
        SELECT c.id, c.code_hash
        FROM identity.recovery_codes AS c
        WHERE c.owner_id = p_owner_id AND c.used_at IS NULL
        ORDER BY c.created_at, c.id;
    END
    $function$
    """,
    r"""
    CREATE FUNCTION identity.open_session(
      p_session_id uuid,
      p_owner_id uuid,
      p_token_hash bytea,
      p_at timestamptz,
      p_absolute_expires_at timestamptz,
      p_totp_step bigint,
      p_recovery_code_id uuid,
      p_user_agent_class text,
      p_attempt_id uuid,
      p_login_hash bytea,
      p_audit_id uuid,
      p_correlation_id text
    )
    RETURNS void
    LANGUAGE plpgsql VOLATILE SECURITY DEFINER
    SET search_path = pg_catalog, pg_temp
    AS $function$
    DECLARE
      v_scope uuid :=
        NULLIF(pg_catalog.current_setting('app.owner_id', true), '')::uuid;
      v_method text;
    BEGIN
      IF p_session_id IS NULL THEN
        RAISE EXCEPTION 'p_session_id must not be null' USING ERRCODE = '22023';
      END IF;
      IF p_owner_id IS NULL THEN
        RAISE EXCEPTION 'p_owner_id must not be null' USING ERRCODE = '22023';
      END IF;
      IF p_token_hash IS NULL OR pg_catalog.octet_length(p_token_hash) <> 32 THEN
        RAISE EXCEPTION 'p_token_hash must be 32 bytes' USING ERRCODE = '22023';
      END IF;
      IF p_at IS NULL OR NOT pg_catalog.isfinite(p_at) THEN
        RAISE EXCEPTION 'p_at must be a finite time' USING ERRCODE = '22023';
      END IF;
      IF p_absolute_expires_at IS NULL
        OR NOT pg_catalog.isfinite(p_absolute_expires_at)
        OR p_absolute_expires_at <= p_at
      THEN
        RAISE EXCEPTION 'p_absolute_expires_at must be a finite time after p_at'
          USING ERRCODE = '22023';
      END IF;
      IF (p_totp_step IS NULL) = (p_recovery_code_id IS NULL) THEN
        RAISE EXCEPTION 'exactly one of p_totp_step and p_recovery_code_id must be set'
          USING ERRCODE = '22023';
      END IF;
      IF p_totp_step <= 0 THEN
        RAISE EXCEPTION 'p_totp_step must be positive' USING ERRCODE = '22023';
      END IF;
      IF p_user_agent_class IS NULL
        OR p_user_agent_class NOT IN ('desktop', 'mobile', 'other')
      THEN
        RAISE EXCEPTION 'p_user_agent_class must be desktop, mobile or other'
          USING ERRCODE = '22023';
      END IF;
      IF p_attempt_id IS NULL THEN
        RAISE EXCEPTION 'p_attempt_id must not be null' USING ERRCODE = '22023';
      END IF;
      IF p_login_hash IS NULL OR pg_catalog.octet_length(p_login_hash) <> 32 THEN
        RAISE EXCEPTION 'p_login_hash must be 32 bytes' USING ERRCODE = '22023';
      END IF;
      IF p_audit_id IS NULL THEN
        RAISE EXCEPTION 'p_audit_id must not be null' USING ERRCODE = '22023';
      END IF;
      IF p_correlation_id IS NULL OR p_correlation_id !~ '^[0-9a-fA-F-]{36}$' THEN
        RAISE EXCEPTION 'p_correlation_id must be a correlation ID'
          USING ERRCODE = '22023';
      END IF;
      IF v_scope IS NOT NULL AND v_scope <> p_owner_id THEN
        RAISE EXCEPTION 'owner scope mismatch' USING ERRCODE = '42501';
      END IF;

      -- One sign-in of an owner at a time: a second waits here until the first ends,
      -- then sees its step, its burnt code and its session.
      PERFORM 1 FROM identity.owners AS o WHERE o.id = p_owner_id FOR UPDATE;
      IF NOT FOUND THEN
        RAISE EXCEPTION 'p_owner_id names no owner' USING ERRCODE = '22023';
      END IF;

      IF p_totp_step IS NOT NULL THEN
        -- The check and the write are one statement.
        UPDATE identity.owners AS o
        SET totp_last_step = p_totp_step
        WHERE o.id = p_owner_id AND o.totp_last_step < p_totp_step;
        IF NOT FOUND THEN
          RAISE EXCEPTION 'totp_replay' USING ERRCODE = 'KP001';
        END IF;
        v_method := 'totp';
      ELSE
        -- Only an unused code of this owner burns.
        UPDATE identity.recovery_codes AS c
        SET used_at = p_at
        WHERE c.id = p_recovery_code_id
          AND c.owner_id = p_owner_id
          AND c.used_at IS NULL;
        IF NOT FOUND THEN
          RAISE EXCEPTION 'recovery_code_used' USING ERRCODE = 'KP002';
        END IF;
        -- Signing in with a recovery code ends every other session of this owner
        -- (ACC-02). The new session is inserted below, so it is not among them.
        UPDATE identity.sessions AS s
        SET revoked_at = p_at
        WHERE s.owner_id = p_owner_id AND s.revoked_at IS NULL;
        v_method := 'recovery_code';
      END IF;

      INSERT INTO identity.sessions (
        id, owner_id, token_hash, created_at, last_seen_at, absolute_expires_at,
        user_agent_class
      )
      VALUES (
        p_session_id, p_owner_id, p_token_hash, p_at, p_at, p_absolute_expires_at,
        p_user_agent_class
      );
      INSERT INTO identity.signin_attempts (id, login_hash, succeeded, reason, at)
      VALUES (p_attempt_id, p_login_hash, true, 'ok', p_at);
      INSERT INTO audit.events (
        id, owner_id, actor, action, object_type, object_id, result, correlation_id,
        details
      )
      VALUES (
        p_audit_id,
        p_owner_id,
        'owner',
        'auth.signin',
        'identity.session',
        p_session_id,
        'success',
        p_correlation_id,
        pg_catalog.jsonb_build_object('method', v_method)
      );
    END
    $function$
    """,
    r"""
    CREATE FUNCTION identity.resolve_session(
      p_token_hash bytea, p_at timestamptz, p_idle_seconds int
    )
    RETURNS TABLE (session_id uuid, owner_id uuid, step_up_at timestamptz)
    LANGUAGE plpgsql VOLATILE SECURITY DEFINER
    SET search_path = pg_catalog, pg_temp
    AS $function$
    DECLARE
      v_scope uuid :=
        NULLIF(pg_catalog.current_setting('app.owner_id', true), '')::uuid;
    BEGIN
      IF p_token_hash IS NULL OR pg_catalog.octet_length(p_token_hash) <> 32 THEN
        RAISE EXCEPTION 'p_token_hash must be 32 bytes' USING ERRCODE = '22023';
      END IF;
      IF p_at IS NULL OR NOT pg_catalog.isfinite(p_at) THEN
        RAISE EXCEPTION 'p_at must be a finite time' USING ERRCODE = '22023';
      END IF;
      IF p_idle_seconds IS NULL OR p_idle_seconds <= 0 THEN
        RAISE EXCEPTION 'p_idle_seconds must be positive' USING ERRCODE = '22023';
      END IF;
      -- token_hash is unique, so at most one row. Both expiry bounds are strict.
      UPDATE identity.sessions AS s
      SET last_seen_at = p_at
      WHERE s.token_hash = p_token_hash
        AND s.revoked_at IS NULL
        AND p_at < s.absolute_expires_at
        AND p_at < s.last_seen_at + pg_catalog.make_interval(secs => p_idle_seconds)
        AND (v_scope IS NULL OR s.owner_id = v_scope)
      RETURNING s.id, s.owner_id, s.step_up_at
      INTO session_id, owner_id, step_up_at;
      IF FOUND THEN
        RETURN NEXT;
      END IF;
    END
    $function$
    """,
)

# A new function is executable by PUBLIC until revoked. Only kanakku_api may run these.
FUNCTION_GRANTS: Final[tuple[str, ...]] = (
    """
    REVOKE EXECUTE ON FUNCTION
      identity.signin_lookup(text),
      identity.signin_throttle_state(timestamptz),
      identity.record_signin_failure(uuid, bytea, text, timestamptz, uuid, text),
      identity.signin_recovery_codes(uuid),
      identity.open_session(
        uuid, uuid, bytea, timestamptz, timestamptz, bigint, uuid, text, uuid, bytea,
        uuid, text
      ),
      identity.resolve_session(bytea, timestamptz, int)
    FROM PUBLIC
    """,
    """
    GRANT EXECUTE ON FUNCTION
      identity.signin_lookup(text),
      identity.signin_throttle_state(timestamptz),
      identity.record_signin_failure(uuid, bytea, text, timestamptz, uuid, text),
      identity.signin_recovery_codes(uuid),
      identity.open_session(
        uuid, uuid, bytea, timestamptz, timestamptz, bigint, uuid, text, uuid, bytea,
        uuid, text
      ),
      identity.resolve_session(bytea, timestamptz, int)
    TO kanakku_api
    """,
)


def upgrade() -> None:
    for statement in TABLES:
        op.execute(statement)
    apply_owner_rls(op, "identity.owners", owner_column="id")
    apply_owner_rls(op, "identity.recovery_codes")
    apply_owner_rls(op, "identity.sessions")
    apply_owner_rls(op, "identity.totp_enrolments")
    for statement in TABLE_GRANTS:
        op.execute(statement)
    for statement in FUNCTIONS:
        op.execute(statement)
    for statement in FUNCTION_GRANTS:
        op.execute(statement)


def downgrade() -> None:
    message = "migrations are forward-only (ARCHITECTURE 7.9)"
    raise NotImplementedError(message)
