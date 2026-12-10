"""The web layer: app factory, problem details, liveness, readiness, and the security
gate with its route dependencies.

This package imports `kanakku.kernel`, `kanakku.platform.telemetry`,
`kanakku.platform.security` (sessions and CSRF, for the gate), and from
`kanakku.platform.db` the maintenance flag and the unit of work.
"""
