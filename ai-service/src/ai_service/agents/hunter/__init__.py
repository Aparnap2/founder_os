"""Zombie Hunter Agent for OpsMate.

Automatic detection and cleanup of unattached AWS resources.
"""

from ai_service.agents.hunter.state import HunterState
from ai_service.agents.hunter.nodes import (
    scan_zombies,
    calculate_waste,
    generate_slack_blocks,
    execute_cleanup,
    format_hunter_report,
)
from ai_service.agents.hunter.graph import (
    build_hunter_graph,
    run_hunter_scan,
)

__all__ = [
    "HunterState",
    "scan_zombies",
    "calculate_waste",
    "generate_slack_blocks",
    "execute_cleanup",
    "format_hunter_report",
    "build_hunter_graph",
    "run_hunter_scan",
]
