"""Guard State for Access Guard Agent.

Defines the state for monitoring and revoking access on team departure.
"""

from datetime import datetime
from typing import Optional
from typing_extensions import TypedDict


class DepartedUser(TypedDict):
    """A departed user detected by Guard."""
    iam_user_id: str
    username: str
    email: str
    missing_from: list[str]  # ['slack', 'github']
    access_keys: list[str]
    groups: list[str]
    last_active: Optional[str]


class GuardState(TypedDict):
    """State for Access Guard agent.

    Tracks user access and departure detection:
    - Current IAM users from AWS
    - Slack workspace members
    - GitHub org members
    - Detected departed users
    - Revocation actions
    """
    # Event metadata
    event_id: str
    org_id: str
    urgency: str

    # Current state from integrations
    iam_users: list[dict]
    slack_members: list[str]  # List of emails
    github_members: list[str]  # List of emails

    # Departure detection
    departed_users: list[dict]
    stale_users: list[dict]  # Users inactive for N days

    # Revocation actions
    users_to_revoke: list[str]
    approved_for_revocation: bool
    approval_action: Optional[str]
    approved_by: Optional[str]

    # Execution results
    revoked_users: list[str]
    removed_from_groups: dict[str, list[str]]  # username -> groups removed
    deleted_access_keys: dict[str, list[str]]  # username -> keys deleted
    failed_revocations: dict[str, str]  # username -> error

    # Metadata
    scan_timestamp: str
    dry_run: bool
    status: str
    error_message: Optional[str]
    slack_message: Optional[dict]


def create_initial_guard_state(
    event_id: str,
    urgency: str = "medium",
    org_id: str = "default",
    dry_run: bool = True,
) -> GuardState:
    """Create initial GuardState for an access audit.

    Args:
        event_id: Unique event identifier
        urgency: Urgency level (low, medium, high)
        org_id: Organization ID
        dry_run: Whether to run in dry-run mode

    Returns:
        Initial GuardState dict
    """
    return {
        # Event metadata
        "event_id": event_id,
        "org_id": org_id,
        "urgency": urgency,

        # Current state from integrations
        "iam_users": [],
        "slack_members": [],
        "github_members": [],

        # Departure detection
        "departed_users": [],
        "stale_users": [],

        # Revocation actions
        "users_to_revoke": [],
        "approved_for_revocation": False,
        "approval_action": None,
        "approved_by": None,

        # Execution results
        "revoked_users": [],
        "removed_from_groups": {},
        "deleted_access_keys": {},
        "failed_revocations": {},

        # Metadata
        "scan_timestamp": datetime.utcnow().isoformat(),
        "dry_run": dry_run,
        "status": "pending",
        "error_message": None,
        "slack_message": None,
    }
