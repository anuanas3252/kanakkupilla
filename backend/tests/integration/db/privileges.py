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
]
