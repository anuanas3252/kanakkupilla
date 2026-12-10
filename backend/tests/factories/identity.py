"""The seeded owner for tests (Task 15, ruling G6).

`seed_owner` writes an owner, as `cli.py create-owner` would, straight into the
database as kanakku_migrator (ruling G5: fixtures may seed as the migrator). It uses the
identity domain rules, so the stored values are the ones the API checks:

- `password_hash` is `hash_password(password)` (Argon2id).
- `totp_secret_ct` is the base32 secret, as ASCII bytes, sealed with
  `aad = totp_aad(owner_id)`. The helper and the plaintext form belong to production
  code (`modules/identity/domain/totp.py`); this factory imports them, so it seals the
  way `create-owner` does.
- Ten new recovery codes, stored as `hash_recovery_code(code)`.

The plain values come back in `SeededOwner`, so a test can sign in. `clean_db` empties
the tables before each test, and `identity.owners` holds one owner at most, so a test
seeds its own owner.
"""

from dataclasses import dataclass
from typing import Final
from uuid import UUID

from sqlalchemy import Engine, text

from kanakku.kernel.ids import new_id
from kanakku.modules.identity.domain.passwords import hash_password
from kanakku.modules.identity.domain.recovery import (
    hash_recovery_code,
    new_recovery_codes,
)
from kanakku.modules.identity.domain.totp import totp_aad
from kanakku.platform.security.crypto import Sealer

OWNER_PASSWORD: Final = "correct horse battery"
# The RFC 6238 test secret ("12345678901234567890"), in base32.
RFC_SECRET: Final = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"

_INSERT_OWNER: Final = text(
    "INSERT INTO identity.owners (id, login, password_hash, totp_secret_ct)"
    " VALUES (:id, :login, :password_hash, :totp_secret_ct)"
)
_INSERT_RECOVERY_CODE: Final = text(
    "INSERT INTO identity.recovery_codes (id, owner_id, code_hash)"
    " VALUES (:id, :owner_id, :code_hash)"
)


@dataclass(frozen=True, slots=True)
class SeededOwner:
    owner_id: UUID
    login: str
    password: str
    totp_secret: str
    recovery_codes: list[str]


def seed_owner(
    migrator_engine: Engine,
    sealer: Sealer,
    *,
    login: str = "owner",
    password: str = OWNER_PASSWORD,
    totp_secret: str = RFC_SECRET,
) -> SeededOwner:
    """Insert one owner with ten unused recovery codes, as the migrator."""
    owner_id = new_id()
    codes = new_recovery_codes()
    # Hash before the transaction opens: Argon2 takes a while.
    owner = {
        "id": owner_id,
        "login": login,
        "password_hash": hash_password(password),
        "totp_secret_ct": sealer.seal(
            totp_secret.encode("ascii"), aad=totp_aad(owner_id)
        ),
    }
    code_rows = [
        {"id": new_id(), "owner_id": owner_id, "code_hash": hash_recovery_code(code)}
        for code in codes
    ]
    with migrator_engine.begin() as c:
        c.execute(_INSERT_OWNER, owner)
        c.execute(_INSERT_RECOVERY_CODE, code_rows)
    return SeededOwner(
        owner_id=owner_id,
        login=login,
        password=password,
        totp_secret=totp_secret,
        recovery_codes=codes,
    )
