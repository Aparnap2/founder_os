"""Hunter State for Zombie Hunter Agent.

Defines the state for scanning and cleaning up zombie AWS resources.
"""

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
    scan_timestamp: str
    org_id: str
    dry_run: bool
    error_message: Optional[str]
