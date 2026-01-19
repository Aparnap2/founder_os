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
    shutdown_reason: str
    dry_run: bool

    # Results
    stopped_instances: list[str]
    skipped_instances: list[str]
    shutdown_time: Optional[datetime]
    error_message: Optional[str]

    # Metadata
    check_timestamp: datetime
    org_id: str
