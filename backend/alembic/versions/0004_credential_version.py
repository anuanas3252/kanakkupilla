"""Identity: sign-in checks the credential version (Task 20; SR-08, SR-12, SEC-05).

Revision ID: 0004
Revises: 0003

The race this closes
--------------------
Sign-in reads the owner's credentials with `identity.signin_lookup`, verifies the
password and the second factor in the API (Argon2 takes a while, and no lock is held
meanwhile), and only then calls `identity.open_session`. Under 0003, `open_session`
re-checked only the TOTP step or that the recovery code was unused. A sign-in that
straddled a credential change (a new password, new recovery codes, or a new TOTP
secret) could therefore open a session with the OLD credentials after the change had
committed and revoked the other sessions.

Every credential change increments `identity.owners.version` in the transaction that
changes the credential, with the owner row locked first. So:

- `identity.signin_lookup(p_login)` also returns the owner's `version`, read with the
  credentials it returns.
- `identity.open_session(...)` takes that version as `p_expected_version`. Right after
  it locks the owner row (`FOR UPDATE`, which waits for a credential change in flight
  and then sees its committed row), it refuses with SQLSTATE KP003 when the owner's
  version differs. Nothing is written then: no session, no used step, no burnt code,
  no revocation, no log or audit row. The API maps KP003, like KP001 and KP002, to
  "Sign-in failed." and records the failure.

The message of KP003 is fixed (`credentials_changed`) and names no value.

Everything else about the two functions is as in 0003, which documents them: SECURITY
DEFINER, owned by kanakku_migrator, `SET search_path = pg_catalog, pg_temp`, every
function and table named in full, every argument checked first with SQLSTATE 22023
and a fixed message (`p_expected_version` must be a positive version; NULL would make
the comparison unknown and skip the check), not STRICT, the owner-scope check (42501),
EXECUTE revoked from PUBLIC and granted to kanakku_api only.

A function's result type and argument list cannot change in place, so both functions
are dropped and created again. The new `open_session` has one more argument, so the
old signature would stay callable if it were not dropped. The statements run in the
migration's one transaction, so no caller sees the functions missing.

Migrations are forward-only (ARCHITECTURE 7.9), so there is no downgrade.
"""

from typing import Final

from alembic import op

revision: Final = "0004"
down_revision: Final = "0003"
branch_labels: Final = None
depends_on: Final = None

DROPS: Final[tuple[str, ...]] = (
    """
    DROP FUNCTION identity.open_session(
      uuid, uuid, bytea, timestamptz, timestamptz, bigint, uuid, text, uuid, bytea,
      uuid, text
    )
    """,
    "DROP FUNCTION identity.signin_lookup(text)",
)

FUNCTIONS: Final[tuple[str, ...]] = (
    r"""
    CREATE FUNCTION identity.signin_lookup(p_login text)
    RETURNS TABLE (
      owner_id uuid,
      password_hash text,
      totp_secret_ct bytea,
      totp_last_step bigint,
      version int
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
      -- The version is read with the credentials, so it names exactly these.
      RETURN QUERY
        SELECT o.id, o.password_hash, o.totp_secret_ct, o.totp_last_step, o.version
        FROM identity.owners AS o
        WHERE o.login = p_login
          AND (v_scope IS NULL OR o.id = v_scope);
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
      p_correlation_id text,
      p_expected_version int
    )
    RETURNS void
    LANGUAGE plpgsql VOLATILE SECURITY DEFINER
    SET search_path = pg_catalog, pg_temp
    AS $function$
    DECLARE
      v_scope uuid :=
        NULLIF(pg_catalog.current_setting('app.owner_id', true), '')::uuid;
      v_version int;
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
      -- NULL would make the comparison below unknown, which IF treats as false.
      IF p_expected_version IS NULL OR p_expected_version < 1 THEN
        RAISE EXCEPTION 'p_expected_version must be a positive version'
          USING ERRCODE = '22023';
      END IF;
      IF v_scope IS NOT NULL AND v_scope <> p_owner_id THEN
        RAISE EXCEPTION 'owner scope mismatch' USING ERRCODE = '42501';
      END IF;

      -- One sign-in or credential change of an owner at a time: this waits until the
      -- other ends, then reads the row it committed.
      SELECT o.version INTO v_version
      FROM identity.owners AS o
      WHERE o.id = p_owner_id
      FOR UPDATE;
      IF NOT FOUND THEN
        RAISE EXCEPTION 'p_owner_id names no owner' USING ERRCODE = '22023';
      END IF;
      -- The credentials the caller checked are no longer the owner's.
      IF v_version <> p_expected_version THEN
        RAISE EXCEPTION 'credentials_changed' USING ERRCODE = 'KP003';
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
)

# A new function is executable by PUBLIC until revoked. Only kanakku_api may run these.
FUNCTION_GRANTS: Final[tuple[str, ...]] = (
    """
    REVOKE EXECUTE ON FUNCTION
      identity.signin_lookup(text),
      identity.open_session(
        uuid, uuid, bytea, timestamptz, timestamptz, bigint, uuid, text, uuid, bytea,
        uuid, text, int
      )
    FROM PUBLIC
    """,
    """
    GRANT EXECUTE ON FUNCTION
      identity.signin_lookup(text),
      identity.open_session(
        uuid, uuid, bytea, timestamptz, timestamptz, bigint, uuid, text, uuid, bytea,
        uuid, text, int
      )
    TO kanakku_api
    """,
)


def upgrade() -> None:
    for statement in DROPS:
        op.execute(statement)
    for statement in FUNCTIONS:
        op.execute(statement)
    for statement in FUNCTION_GRANTS:
        op.execute(statement)


def downgrade() -> None:
    message = "migrations are forward-only (ARCHITECTURE 7.9)"
    raise NotImplementedError(message)
