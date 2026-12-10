"""The identity module's public surface: what other modules and entrypoints may import
(ARCHITECTURE 6.3, rule 3).

`commands.py` only re-exports. `schemas.py` defines the request and response types
(ARCHITECTURE 6.2). The API entry point, which composes the app, also
wires the module's `router` and `deps` directly.
"""
