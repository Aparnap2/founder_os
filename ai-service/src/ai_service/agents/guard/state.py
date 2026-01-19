"""Guard State for Access Guard Agent.

Defines the state for monitoring and revoking access on team departure.
"""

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
    org_id: str
    dry_run: bool
    error_message: Optional[str]
