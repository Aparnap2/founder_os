"""OpsMate Agents Package.

Contains vertical-specific agents:
- Sentinel: PR compliance and deployment policy enforcement
- Watchman: Night Watchman for staging instance management
- Hunter: Zombie Hunter for unattached resource cleanup
- Guard: Access Guard for departure-based access revocation
"""

from ai_service.agents.sentinel.graph import (
    SentinelState,
    create_sentinel_graph,
    get_sentinel_graph,
    run_sentinel_workflow,
    ainvoke_sentinel,
)
from ai_service.agents.watchman import (
    WatchmanState,
    run_watchman_check,
    build_watchman_graph,
)
from ai_service.agents.hunter import (
    HunterState,
    run_hunter_scan,
    build_hunter_graph,
)
from ai_service.agents.guard import (
    GuardState,
    run_guard_scan,
    build_guard_graph,
)

__all__ = [
    # Sentinel
    "SentinelState",
    "create_sentinel_graph",
    "get_sentinel_graph",
    "run_sentinel_workflow",
    "ainvoke_sentinel",
    # Watchman
    "WatchmanState",
    "run_watchman_check",
    "build_watchman_graph",
    # Hunter
    "HunterState",
    "run_hunter_scan",
    "build_hunter_graph",
    # Guard
    "GuardState",
    "run_guard_scan",
    "build_guard_graph",
]
