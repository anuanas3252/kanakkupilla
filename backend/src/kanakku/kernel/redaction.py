"""The log field allowlist (SR-20).

A log line may carry only the keys named here, plus the keys the formatter builds
itself (`ts`, `level`, `logger`, `event`, `exc_type`, `exc_frames`). Anything else is
dropped, so money values, payees, document text, prompts, and tokens cannot reach a log
by accident.

This module imports only the standard library.
"""

from collections.abc import Mapping
from typing import Final

SAFE_LOG_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "service",
        "correlation_id",
        "route",
        "method",
        "status",
        "duration_ms",
        "module",
        "result",
        "error_code",
        "session_id",
    }
)


def redact_mapping(
    data: Mapping[str, object], allowed: frozenset[str]
) -> dict[str, object]:
    """Return a new dict with only the keys in `allowed`.

    The filter looks at top-level keys only. It keeps each allowed value as it is.
    """
    return {key: value for key, value in data.items() if key in allowed}
