"""The identity tables as SQLAlchemy Core `Table` objects (schema `identity`).

Migration `0003_identity` creates these tables in plain SQL, with their checks, grants,
row-level security and the sign-in functions. These objects only describe the columns
for queries; they never create anything. `tests/integration/identity` checks that they
match the database.

- `owners`: the single owner (RLS on `id`). `totp_secret_ct` is the TOTP secret sealed
  with the app key and `aad = owner_id.bytes + b"/totp"`.
- `recovery_codes`: Argon2id hashes of the owner's single-use codes.
- `sessions`: one row per sign-in. `token_hash` is the SHA-256 of the cookie token;
  the token itself is never stored.
- `totp_enrolments`: pending TOTP secrets, sealed, until confirmed or expired.
- `signin_attempts`: the sign-in log the throttle counts. It has no owner and no
  runtime grant; only the identity definer functions use it.
"""

from typing import Final

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    MetaData,
    Table,
    Text,
    Uuid,
)

SCHEMA: Final = "identity"

metadata: Final = MetaData(schema=SCHEMA)

_OWNER_FK: Final = f"{SCHEMA}.owners.id"

owners: Final = Table(
    "owners",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("login", Text, nullable=False),
    Column("password_hash", Text, nullable=False),
    Column("totp_secret_ct", LargeBinary, nullable=False),
    Column("totp_last_step", BigInteger, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("version", Integer, nullable=False),
)

recovery_codes: Final = Table(
    "recovery_codes",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("owner_id", Uuid, ForeignKey(_OWNER_FK, ondelete="CASCADE"), nullable=False),
    Column("code_hash", Text, nullable=False),
    Column("used_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

sessions: Final = Table(
    "sessions",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("owner_id", Uuid, ForeignKey(_OWNER_FK, ondelete="CASCADE"), nullable=False),
    Column("token_hash", LargeBinary, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("last_seen_at", DateTime(timezone=True), nullable=False),
    Column("absolute_expires_at", DateTime(timezone=True), nullable=False),
    Column("revoked_at", DateTime(timezone=True)),
    Column("step_up_at", DateTime(timezone=True)),
    Column("user_agent_class", Text, nullable=False),
)

totp_enrolments: Final = Table(
    "totp_enrolments",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("owner_id", Uuid, ForeignKey(_OWNER_FK, ondelete="CASCADE"), nullable=False),
    Column("secret_ct", LargeBinary, nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("consumed_at", DateTime(timezone=True)),
)

signin_attempts: Final = Table(
    "signin_attempts",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("login_hash", LargeBinary, nullable=False),
    Column("succeeded", Boolean, nullable=False),
    Column("reason", Text, nullable=False),
    Column("at", DateTime(timezone=True), nullable=False),
)
