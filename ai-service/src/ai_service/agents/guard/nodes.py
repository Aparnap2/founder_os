"""Guard Nodes for Access Guard Agent.

Contains the core logic nodes for:
- scan_access: Collect IAM users and external membership data
- detect_departures: Find users missing from Slack/GitHub
- check_stale: Find inactive users
- generate_alerts: Create Slack alerts for departed users
- execute_revocation: Remove access for departed users
"""

import logging
from datetime import datetime
from typing import Optional

from ai_service.agents.guard.state import GuardState
from ai_service.integrations.aws import AWSClient

logger = logging.getLogger(__name__)


def normalize_email(email: str) -> str:
    """Normalize email address for comparison.

    Removes +suffixes commonly used for email filtering:
    - "bob+work@gmail.com" -> "bob@gmail.com"
    - "ALICE@EXAMPLE.COM" -> "alice@example.com"

    Args:
        email: Email address to normalize

    Returns:
        Normalized email address
    """
    if not email or "@" not in email:
        return email.lower() if email else email

    local, domain = email.split("@", 1)

    # Remove +suffix from local part
    if "+" in local:
        local = local.split("+")[0]

    return f"{local.lower()}@{domain.lower()}"


async def scan_iam_users(
    aws_client: AWSClient,
) -> list[dict]:
    """Scan IAM users from AWS.

    Args:
        aws_client: AWS client for IAM operations

    Returns:
        List of IAM user dicts
    """
    try:
        users = await aws_client.list_iam_users()

        return [
            {
                "iam_user_id": u.id,
                "username": u.name,
                "email": u.email or "",
                "access_keys": u.access_keys,
                "groups": u.groups,
                "last_active": u.last_active.isoformat() if u.last_active else None,
            }
            for u in users
        ]

    except Exception as e:
        logger.error(f"Failed to scan IAM users: {e}")
        return []


async def scan_external_memberships(
    slack_client=None,
    github_client=None,
) -> tuple[Optional[list[str]], Optional[list[str]]]:
    """Scan Slack and GitHub memberships.

    Args:
        slack_client: Optional Slack client
        github_client: Optional GitHub client

    Returns:
        Tuple of (slack_emails or None, github_emails or None).
        Returns None for a platform if the client is missing or lookup fails,
        which prevents false departure detection.
    """
    slack_emails = None
    github_emails = None

    try:
        if slack_client:
            # Would call slack_client.get_workspace_members()
            # For now, just log that we'd scan
            logger.info("Slack client available, would scan workspace members")
            slack_emails = []  # Actual implementation would populate this
        else:
            logger.warn("Slack client not configured, skipping Slack membership scan")
            slack_emails = None
    except Exception as e:
        logger.warning(f"Failed to scan Slack members: {e}")
        slack_emails = None

    try:
        if github_client:
            # Would call github_client.get_org_members()
            # For now, just log that we'd scan
            logger.info("GitHub client available, would scan org members")
            github_emails = []  # Actual implementation would populate this
        else:
            logger.warn("GitHub client not configured, skipping GitHub membership scan")
            github_emails = None
    except Exception as e:
        logger.warning(f"Failed to scan GitHub members: {e}")
        github_emails = None

    return slack_emails, github_emails


def detect_departures(
    iam_users: list[dict],
    slack_emails: Optional[list[str]],
    github_emails: Optional[list[str]],
) -> list[dict]:
    """Detect departed users (in IAM but not in Slack/GitHub).

    Args:
        iam_users: List of IAM user dicts
        slack_emails: List of Slack member emails, or None if unavailable
        github_emails: List of GitHub member emails, or None if unavailable

    Returns:
        List of departed user dicts

    Notes:
        If slack_emails or github_emails is None (service unavailable),
        users are NOT flagged as departed for that platform.
    """
    departed = []

    # Normalize external emails for comparison
    slack_set = {normalize_email(e) for e in slack_emails} if slack_emails is not None else set()
    github_set = {normalize_email(e) for e in github_emails} if github_emails is not None else set()

    for user in iam_users:
        email = user.get("email", "")
        if not email:
            continue

        normalized_email = normalize_email(email)
        missing_from = []

        # Only flag as missing if we successfully retrieved the membership list
        if slack_emails is not None and normalized_email not in slack_set:
            missing_from.append("slack")
        elif slack_emails is None:
            logger.debug(f"Skipping Slack check for {email} (service unavailable)")

        if github_emails is not None and normalized_email not in github_set:
            missing_from.append("github")
        elif github_emails is None:
            logger.debug(f"Skipping GitHub check for {email} (service unavailable)")

        if missing_from:
            departed.append({
                **user,
                "missing_from": missing_from,
            })

    logger.info(f"Detected {len(departed)} departed users")
    return departed


def detect_stale_users(
    iam_users: list[dict],
    inactive_days: int = 30,
) -> list[dict]:
    """Detect users who haven't been active recently.

    Args:
        iam_users: List of IAM user dicts
        inactive_days: Days of inactivity to consider stale

    Returns:
        List of stale user dicts
    """
    from datetime import datetime, timedelta

    cutoff = datetime.utcnow() - timedelta(days=inactive_days)
    stale = []

    for user in iam_users:
        last_active = user.get("last_active")
        if not last_active:
            # User never logged in, consider stale
            stale.append(user)
            continue

        try:
            last_active_dt = datetime.fromisoformat(last_active.replace("Z", "+00:00"))
            if last_active_dt < cutoff:
                stale.append(user)
        except ValueError:
            stale.append(user)

    logger.info(f"Detected {len(stale)} stale users")
    return stale


def generate_guard_alerts(
    departed_users: list[dict],
    stale_users: list[dict],
    dry_run: bool = True,
) -> dict:
    """Generate Slack alerts for access issues.

    Args:
        departed_users: List of departed users
        stale_users: List of stale users
        dry_run: Whether this is a simulation

    Returns:
        Slack block kit dict
    """
    mode = "🔍 *ACCESS GUARD SCAN (DRY RUN)*" if dry_run else "🔐 *ACCESS GUARD ALERT*"

    blocks = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": mode}
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"Scan completed at {datetime.utcnow().strftime('%Y-%m-%d %H:%M')}"
            }
        },
        {
            "type": "divider"
        },
    ]

    # Departed users section
    if departed_users:
        blocks.extend([
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": "*🚨 Departed Users Detected*"
                }
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"Found {len(departed_users)} users in IAM but not in Slack/GitHub:"
                }
            },
        ])

        for user in departed_users[:5]:
            user_text = (
                f"• `{user['username']}` <mailto:{user['email']}|{user['email']}> "
                f"(missing: {', '.join(user['missing_from'])})"
            )
            blocks.append({
                "type": "section",
                "text": {"type": "mrkdwn", "text": user_text}
            })

        if len(departed_users) > 5:
            blocks.append({
                "type": "section",
                "text": {"type": "mrkdwn", "text": f"_...and {len(departed_users) - 5} more_"}
            })

        # Action buttons
        blocks.extend([
            {"type": "divider"},
            {
                "type": "actions",
                "elements": [
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "🔒 Revoke Access"},
                        "style": "danger",
                        "action_id": "guard_revoke_departed"
                    },
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "❌ Skip"},
                        "action_id": "guard_skip"
                    },
                ]
            },
        ])
    else:
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": "✅ *No departed users detected*\nAll IAM users are present in Slack and GitHub."
            }
        })

    # Stale users section
    if stale_users:
        blocks.extend([
            {"type": "divider"},
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*⏰ Stale Users:* {len(stale_users)} users inactive for 30+ days"
                }
            },
        ])

    return {"blocks": blocks}


async def execute_revocation(
    aws_client: AWSClient,
    users_to_revoke: list[str],
    revoke_access_keys: bool = True,
    remove_from_groups: bool = True,
    dry_run: bool = True,
) -> dict:
    """Execute access revocation for departed users.

    Args:
        aws_client: AWS client
        users_to_revoke: List of usernames to revoke
        revoke_access_keys: Delete access keys
        remove_from_groups: Remove from IAM groups
        dry_run: If True, simulate without action

    Returns:
        Dict with revocation results
    """
    result = {
        "revoked_users": [],
        "removed_from_groups": {},
        "deleted_access_keys": {},
        "failed_revocations": {},
    }

    if dry_run:
        logger.info(f"[DRY RUN] Would revoke access for: {users_to_revoke}")
        result["revoked_users"] = users_to_revoke
        return result

    for username in users_to_revoke:
        try:
            removed_groups = []
            deleted_keys = []

            # Remove from groups
            if remove_from_groups:
                removed_groups = await aws_client.remove_user_from_groups(username)
                result["removed_from_groups"][username] = removed_groups

            # Delete access keys
            if revoke_access_keys:
                keys = await aws_client.get_user_access_keys(username)
                for key_id in keys:
                    try:
                        await aws_client.delete_access_key(username, key_id)
                        deleted_keys.append(key_id)
                    except Exception as e:
                        logger.warning(f"Failed to delete key {key_id} for {username}: {e}")
                result["deleted_access_keys"][username] = deleted_keys

            result["revoked_users"].append(username)
            logger.info(f"Revoked access for {username}: groups={removed_groups}, keys={deleted_keys}")

        except Exception as e:
            result["failed_revocations"][username] = str(e)
            logger.error(f"Failed to revoke access for {username}: {e}")

    return result


def format_guard_report(
    departed: list[dict],
    stale: list[dict],
    revoked: dict,
    failed: dict,
    dry_run: bool = True,
) -> str:
    """Format a text report for logging.

    Args:
        departed: Departed users
        stale: Stale users
        revoked: Revocation results
        failed: Failed revocations
        dry_run: Whether this was a dry run

    Returns:
        Formatted report string
    """
    mode = "DRY RUN" if dry_run else "LIVE"

    lines = [
        f"🔐 *Guard Report* ({mode})",
        "",
        f"*Departed Users:* {len(departed)}",
        f"*Stale Users:* {len(stale)}",
        "",
    ]

    if departed:
        lines.append("*Departed:*")
        for u in departed:
            lines.append(f"  - {u['username']} ({u.get('email', 'no email')}) missing: {u['missing_from']}")

    if stale:
        lines.append("*Stale:*")
        for u in stale[:5]:
            lines.append(f"  - {u['username']}")
        if len(stale) > 5:
            lines.append(f"  ... and {len(stale) - 5} more")

    if revoked.get("revoked_users"):
        lines.append(f"*Revoked:* {', '.join(revoked['revoked_users'])}")

    if failed:
        lines.append("*Failed:*")
        for user, err in failed.items():
            lines.append(f"  - {user}: {err}")

    return "\n".join(lines)
