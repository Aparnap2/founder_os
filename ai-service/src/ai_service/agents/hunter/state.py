"""Hunter State for Zombie Hunter Agent.

Defines the state for scanning and cleaning up zombie AWS resources.
"""

from datetime import datetime
from typing import Optional
from typing_extensions import TypedDict


class ZombieResource(TypedDict):
    """A zombie resource detected by Hunter."""
    resource_type: str  # 'volume' or 'snapshot'
    id: str
    size_gb: int
    cost_monthly: float
    age_days: int
    region: str


class HunterState(TypedDict):
    """State for Zombie Hunter agent.

    Tracks zombie scanning and cleanup:
    - Detected zombie volumes and snapshots
    - Monthly cost waste calculation
    - Cleanup actions and results
    """
    # Scan results
    zombie_volumes: list[dict]
    zombie_snapshots: list[dict]
    total_monthly_waste: float

    # Cleanup action
    volumes_to_delete: list[str]
    snapshots_to_delete: list[str]
    approved_for_deletion: bool
    approval_action: Optional[str]  # 'approved', 'rejected', None
    approved_by: Optional[str]  # User or 'slack' for Slack approval

    # Execution results
    deleted_volumes: list[str]
    failed_deletions: dict[str, str]  # volume_id -> error
    deleted_snapshots: list[str]
    failed_snapshot_deletions: dict[str, str]

    # Savings
    monthly_savings: float

    # Metadata
    event_id: str
    urgency: str
    scan_timestamp: str
    org_id: str
    dry_run: bool
    status: str
    error_message: Optional[str]


def create_initial_hunter_state(
    event_id: str,
    urgency: str = "medium",
    org_id: str = "default",
    dry_run: bool = True,
) -> HunterState:
    """Create initial HunterState for a zombie scan.

    Args:
        event_id: Unique event identifier
        urgency: Urgency level (low, medium, high)
        org_id: Organization ID
        dry_run: Whether to run in dry-run mode

    Returns:
        Initial HunterState dict
    """
    return {
        # Scan results
        "zombie_volumes": [],
        "zombie_snapshots": [],
        "total_monthly_waste": 0.0,

        # Cleanup action
        "volumes_to_delete": [],
        "snapshots_to_delete": [],
        "approved_for_deletion": False,
        "approval_action": None,
        "approved_by": None,

        # Execution results
        "deleted_volumes": [],
        "failed_deletions": {},
        "deleted_snapshots": [],
        "failed_snapshot_deletions": {},

        # Savings
        "monthly_savings": 0.0,

        # Metadata
        "event_id": event_id,
        "urgency": urgency,
        "scan_timestamp": datetime.utcnow().isoformat(),
        "org_id": org_id,
        "dry_run": dry_run,
        "status": "pending",
        "error_message": None,
    }
