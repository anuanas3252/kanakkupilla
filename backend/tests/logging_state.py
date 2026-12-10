"""Save and restore the process's logging set-up around a test.

`build_app` configures logging for the whole process (Task 18): it installs the JSON
handler on the root logger and takes uvicorn's loggers back. A test that builds an app
restores the set-up afterwards, so the next test starts from the same state.
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Final

SERVER_LOGGERS: Final = ("uvicorn", "uvicorn.error", "uvicorn.access")


@contextmanager
def preserved_logging() -> Iterator[None]:
    root = logging.getLogger()
    root_state = (list(root.handlers), root.level)
    server_state = {
        name: (list(logger.handlers), logger.propagate, logger.level)
        for name in SERVER_LOGGERS
        for logger in [logging.getLogger(name)]
    }
    try:
        yield
    finally:
        root.handlers[:] = root_state[0]
        root.setLevel(root_state[1])
        for name, (handlers, propagate, level) in server_state.items():
            logger = logging.getLogger(name)
            logger.handlers[:] = handlers
            logger.propagate = propagate
            logger.setLevel(level)
