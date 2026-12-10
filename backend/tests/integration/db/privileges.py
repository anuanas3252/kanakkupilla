"""The expected table privileges of the runtime roles (SR-06, SR-09, ARCHITECTURE 11.4).

Each row is (role, table, privilege, allowed). `test_privileges.py` checks each row with
`has_table_privilege`, which counts grants to PUBLIC and through role membership. A
migration that grants a privilege, or that must not, adds its rows here.
"""

EXPECTED_PRIVILEGES: list[tuple[str, str, str, bool]] = [
    ("kanakku_api", "ops.maintenance", "SELECT", True),
    ("kanakku_api", "ops.maintenance", "UPDATE", False),
    ("kanakku_ai", "ops.maintenance", "UPDATE", False),
    # audit.events is append-only: INSERT and SELECT for the API, nothing else (SR-06).
    ("kanakku_api", "audit.events", "INSERT", True),
    ("kanakku_api", "audit.events", "SELECT", True),
    ("kanakku_api", "audit.events", "UPDATE", False),
    ("kanakku_api", "audit.events", "DELETE", False),
    ("kanakku_worker", "audit.events", "INSERT", False),
    # identity (Task 15). The API reads its owner's rows under RLS. Its UPDATE rights
    # are column grants only, so the table-level UPDATE below is False; the identity
    # schema tests check the exact columns. Only identity.open_session creates a
    # session, and nothing deletes one: a session is revoked, never removed.
    ("kanakku_api", "identity.owners", "SELECT", True),
    ("kanakku_api", "identity.owners", "INSERT", False),
    ("kanakku_api", "identity.owners", "UPDATE", False),
    ("kanakku_api", "identity.owners", "DELETE", False),
    ("kanakku_api", "identity.recovery_codes", "SELECT", True),
    ("kanakku_api", "identity.recovery_codes", "INSERT", True),
    ("kanakku_api", "identity.recovery_codes", "UPDATE", False),
    ("kanakku_api", "identity.recovery_codes", "DELETE", True),
    ("kanakku_api", "identity.sessions", "SELECT", True),
    ("kanakku_api", "identity.sessions", "INSERT", False),
    ("kanakku_api", "identity.sessions", "UPDATE", False),
    ("kanakku_api", "identity.sessions", "DELETE", False),
    ("kanakku_api", "identity.totp_enrolments", "SELECT", True),
    ("kanakku_api", "identity.totp_enrolments", "INSERT", True),
    ("kanakku_api", "identity.totp_enrolments", "UPDATE", False),
    ("kanakku_api", "identity.totp_enrolments", "DELETE", False),
    # The sign-in log has no owner and no runtime grant: only the definer functions
    # read and write it.
    ("kanakku_api", "identity.signin_attempts", "SELECT", False),
    ("kanakku_api", "identity.signin_attempts", "INSERT", False),
    ("kanakku_api", "identity.signin_attempts", "UPDATE", False),
    ("kanakku_api", "identity.signin_attempts", "DELETE", False),
    # No other runtime role reaches identity at all.
    ("kanakku_ai", "identity.owners", "SELECT", False),
    ("kanakku_ai", "identity.sessions", "SELECT", False),
    ("kanakku_worker", "identity.owners", "SELECT", False),
    ("kanakku_dispatcher", "identity.sessions", "SELECT", False),
    ("kanakku_indexer", "identity.recovery_codes", "SELECT", False),
]
