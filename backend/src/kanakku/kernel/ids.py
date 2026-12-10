"""Identifier generation. Every ID is a UUIDv7, so IDs sort by creation time."""

import uuid


def new_id() -> uuid.UUID:
    return uuid.uuid7()
