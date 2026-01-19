"""Night Watchman Agent for OpsMate.

Automatic staging instance management based on team activity.
"""

from ai_service.agents.watchman.state import WatchmanState
from ai_service.agents.watchman.nodes import (
    gather_context,
    check_activity,
    should_shutdown,
    execute_shutdown,
    format_watchman_report,
)
from ai_service.agents.watchman.graph import (
    build_watchman_graph,
    run_watchman_check,
)

__all__ = [
    "WatchmanState",
    "gather_context",
    "check_activity",
    "should_shutdown",
    "execute_shutdown",
    "format_watchman_report",
    "build_watchman_graph",
    "run_watchman_check",
]
