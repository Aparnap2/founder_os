"""Access Guard Agent for OpsMate.

Automatic access monitoring and revocation on team departure.
"""

from ai_service.agents.guard.state import GuardState
from ai_service.agents.guard.nodes import (
    scan_iam_users,
    scan_external_memberships,
    detect_departures,
    detect_stale_users,
    generate_guard_alerts,
    execute_revocation,
    format_guard_report,
)
from ai_service.agents.guard.graph import (
    build_guard_graph,
    run_guard_scan,
)

__all__ = [
    "GuardState",
    "scan_iam_users",
    "scan_external_memberships",
    "detect_departures",
    "detect_stale_users",
    "generate_guard_alerts",
    "execute_revocation",
    "format_guard_report",
    "build_guard_graph",
    "run_guard_scan",
]
