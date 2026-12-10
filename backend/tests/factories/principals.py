"""Principals for tests.

Tests take a `Principal` from here, never from `Principal(...)`. A missing session ID
is filled with a new one, because a session principal always has one (ruling F12).
"""

from uuid import UUID

from kanakku.kernel.ids import new_id
from kanakku.platform.security.principal import Principal


def principal_for_tests(owner_id: UUID, session_id: UUID | None = None) -> Principal:
    """A session principal for `owner_id`, built as session validation builds one."""
    return Principal._from_session(owner_id=owner_id, session_id=session_id or new_id())
