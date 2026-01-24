"""Watchman State for Night Watchman Agent.

Defines the state for the Night Watchman workflow that decides
when to shutdown staging instances based on team activity.
"""

from datetime import datetime
from typing import Optional
from typing_extensions import TypedDict


class WatchmanState(TypedDict):
    """State for Night Watchman agent.

    Tracks context for shutdown decision:
    - Developer activity (commits in last 30 mins)
    - Linear ticket urgency
    - Instance status
    - Shutdown decision and results
    """
    # Event metadata
    event_id: str
    org_id: str
    urgency: str

    # Context from graph
    active_developers: int
    last_commit_time: Optional[datetime]
    urgent_tickets_count: int
    urgent_ticket_details: list[dict]

    # Instance context
    staging_instance_ids: list[str]
    staging_instances_running: int

    # Decision
    should_shutdown: bool
    decision_reason: str
    dry_run: bool

    # Results
    stopped_instances: list[str]
    skipped_instances: list[str]
    shutdown_time: Optional[datetime]
    error_message: Optional[str]

    # Metadata
    check_timestamp: datetime
    status: str


def create_initial_watchman_state(
    event_id: str,
    org_id: str = "default",
    urgency: str = "medium",
    dry_run: bool = True,
) -> WatchmanState:
    """Create initial WatchmanState for a watchman check.

    Args:
        event_id: Unique event identifier
        org_id: Organization ID
        urgency: Urgency level (low, medium, high)
        dry_run: Whether to run in dry-run mode

    Returns:
        Initial WatchmanState dict
    """
    now = datetime.utcnow()
    return {
        # Event metadata
        "event_id": event_id,
        "org_id": org_id,
        "urgency": urgency,

        # Context from graph
        "active_developers": 0,
        "last_commit_time": None,
        "urgent_tickets_count": 0,
        "urgent_ticket_details": [],

        # Instance context
        "staging_instance_ids": [],
        "staging_instances_running": 0,

        # Decision
        "should_shutdown": False,
        "decision_reason": "",
        "dry_run": dry_run,

        # Results
        "stopped_instances": [],
        "skipped_instances": [],
        "shutdown_time": None,
        "error_message": None,

        # Metadata
        "check_timestamp": now,
        "status": "pending",
    }
