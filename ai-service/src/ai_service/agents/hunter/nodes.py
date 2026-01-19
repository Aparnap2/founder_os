"""Hunter Nodes for Zombie Hunter Agent.

Contains the core logic nodes for:
- scan_zombies: Find unattached EBS volumes and old snapshots
- calculate_waste: Calculate monthly cost waste
- generate_report: Create Slack message with action blocks
- execute_cleanup: Delete approved resources
"""

import logging
from datetime import datetime
from typing import Optional

from ai_service.agents.hunter.state import HunterState
from ai_service.integrations.aws import AWSClient

logger = logging.getLogger(__name__)


async def scan_zombies(
    aws_client: AWSClient,
) -> dict:
    """Scan for zombie AWS resources.

    Finds:
    - Unattached EBS volumes (available state)
    - EBS snapshots older than threshold

    Args:
        aws_client: AWS client for EC2 operations

    Returns:
        Dict with zombie_volumes, zombie_snapshots, total_monthly_waste
    """
    scan_result = {
        "zombie_volumes": [],
        "zombie_snapshots": [],
        "total_monthly_waste": 0.0,
        "scan_timestamp": datetime.utcnow().isoformat(),
    }

    try:
        # Scan zombie volumes
        volumes = await aws_client.get_zombie_volumes()

        for vol in volumes:
            scan_result["zombie_volumes"].append({
                "resource_type": "volume",
                "id": vol.id,
                "size_gb": vol.size_gb,
                "cost_monthly": vol.cost_monthly,
                "age_days": None,  # Volumes don't have age in the model
                "region": aws_client.aws_region,
            })
            scan_result["total_monthly_waste"] += vol.cost_monthly

        logger.info(f"Found {len(volumes)} zombie volumes")

        # Scan old snapshots (older than 30 days by default)
        snapshots = await aws_client.get_old_snapshots(days_old=30)

        for snap in snapshots:
            scan_result["zombie_snapshots"].append({
                "resource_type": "snapshot",
                "id": snap["id"],
                "size_gb": snap["size_gb"],
                "cost_monthly": snap["cost_monthly"],
                "age_days": snap["age_days"],
                "region": aws_client.aws_region,
            })
            scan_result["total_monthly_waste"] += snap["cost_monthly"]

        logger.info(f"Found {len(snapshots)} old snapshots")

    except Exception as e:
        logger.error(f"Zombie scan failed: {e}")
        scan_result["error_message"] = str(e)

    return scan_result


def calculate_waste(
    zombie_volumes: list[dict],
    zombie_snapshots: list[dict],
) -> dict:
    """Calculate monthly waste from zombie resources.

    Args:
        zombie_volumes: List of zombie volume dicts
        zombie_snapshots: List of old snapshot dicts

    Returns:
        Dict with waste breakdown and total
    """
    volume_waste = sum(v["cost_monthly"] for v in zombie_volumes)
    snapshot_waste = sum(s["cost_monthly"] for s in zombie_snapshots)

    return {
        "volume_waste": volume_waste,
        "snapshot_waste": snapshot_waste,
        "total_monthly_waste": volume_waste + snapshot_waste,
        "volume_count": len(zombie_volumes),
        "snapshot_count": len(zombie_snapshots),
    }


def generate_slack_blocks(
    zombie_volumes: list[dict],
    zombie_snapshots: list[dict],
    waste: dict,
    dry_run: bool = True,
) -> dict:
    """Generate Slack blocks with zombie report and action buttons.

    Args:
        zombie_volumes: List of zombie volumes
        zombie_snapshots: List of old snapshots
        waste: Waste calculation dict
        dry_run: Whether this is a simulation

    Returns:
        Slack block kit dict
    """
    mode = "🔍 *ZOMBIE SCAN (DRY RUN)*" if dry_run else "🧟 *ZOMBIE HUNTER REPORT*"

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
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": "*💀 Zombie Resources Detected*"
            }
        },
        {
            "type": "section",
            "fields": [
                {
                    "type": "mrkdwn",
                    "text": f"*Unattached Volumes:*\n{len(zombie_volumes)} volumes"
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Old Snapshots:*\n{len(zombie_snapshots)} snapshots"
                },
            ]
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*💸 Monthly Waste:* `${waste['total_monthly_waste']:.2f}`"
            }
        },
    ]

    # Add volume details if any
    if zombie_volumes:
        volume_text = "\n".join([
            f"• `{v['id']}` - {v['size_gb']}GB - ${v['cost_monthly']:.2f}/mo"
            for v in zombie_volumes[:5]  # Limit to 5 for readability
        ])
        if len(zombie_volumes) > 5:
            volume_text += f"\n• ...and {len(zombie_volumes) - 5} more"
        blocks.append({
            "type": "section",
            "text": {"type": "mrkdwn", "text": f"*EBS Volumes:*\n{volume_text}"}
        })

    # Add snapshot details if any
    if zombie_snapshots:
        snapshot_text = "\n".join([
            f"• `{s['id']}` - {s['size_gb']}GB - {s['age_days']} days old"
            for s in zombie_snapshots[:5]
        ])
        if len(zombie_snapshots) > 5:
            snapshot_text += f"\n• ...and {len(zombie_snapshots) - 5} more"
        blocks.append({
            "type": "section",
            "text": {"type": "mrkdwn", "text": f"*Snapshots:*\n{snapshot_text}"}
        })

    # Add action buttons
    action_text = "Approve & Delete" if not dry_run else "Simulate Delete"
    blocks.extend([
        {"type": "divider"},
        {
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": f"✅ {action_text}"},
                    "style": "primary",
                    "action_id": "hunter_delete_zombies"
                },
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "❌ Skip"},
                    "action_id": "hunter_skip"
                },
            ]
        },
        {
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": "💡 *Tip:* Enable Slack notifications to get alerts when zombies are found."
                }
            ]
        }
    ])

    return {"blocks": blocks}


async def execute_cleanup(
    aws_client: AWSClient,
    volumes_to_delete: list[str],
    snapshots_to_delete: list[str],
    dry_run: bool = True,
) -> dict:
    """Execute zombie resource cleanup.

    Args:
        aws_client: AWS client
        volumes_to_delete: List of volume IDs to delete
        snapshots_to_delete: List of snapshot IDs to delete
        dry_run: If True, simulate without deletion

    Returns:
        Dict with deletion results
    """
    result = {
        "deleted_volumes": [],
        "failed_deletions": {},
        "deleted_snapshots": [],
        "failed_snapshot_deletions": {},
        "monthly_savings": 0.0,
    }

    if dry_run:
        logger.info(f"[DRY RUN] Would delete {len(volumes_to_delete)} volumes and {len(snapshots_to_delete)} snapshots")
        result["deleted_volumes"] = volumes_to_delete
        result["deleted_snapshots"] = snapshots_to_delete
        return result

    # Delete volumes
    for volume_id in volumes_to_delete:
        try:
            await aws_client.delete_volume(volume_id, dry_run=False)
            result["deleted_volumes"].append(volume_id)
            logger.info(f"Deleted zombie volume: {volume_id}")
        except Exception as e:
            result["failed_deletions"][volume_id] = str(e)
            logger.error(f"Failed to delete volume {volume_id}: {e}")

    # Delete snapshots (if method exists)
    for snapshot_id in snapshots_to_delete:
        try:
            # Note: AWS EC2 delete_snapshot method
            aws_client.ec2.delete_snapshot(SnapshotId=snapshot_id)
            result["deleted_snapshots"].append(snapshot_id)
            logger.info(f"Deleted old snapshot: {snapshot_id}")
        except Exception as e:
            result["failed_snapshot_deletions"][snapshot_id] = str(e)
            logger.error(f"Failed to delete snapshot {snapshot_id}: {e}")

    return result


def format_hunter_report(
    waste: dict,
    deleted: dict,
    failed: dict,
    dry_run: bool = True,
) -> str:
    """Format a text report for logging.

    Args:
        waste: Waste calculation dict
        deleted: Deleted resources dict
        failed: Failed deletions dict
        dry_run: Whether this was a dry run

    Returns:
        Formatted report string
    """
    mode = "DRY RUN" if dry_run else "LIVE"

    lines = [
        f"🧟 *Hunter Report* ({mode})",
        "",
        f"*Zombies Found:*",
        f"  - Volumes: {waste['volume_count']} (${waste['volume_waste']:.2f}/mo)",
        f"  - Snapshots: {waste['snapshot_count']} (${waste['snapshot_waste']:.2f}/mo)",
        f"  - Total Waste: ${waste['total_monthly_waste']:.2f}/mo",
        "",
    ]

    if deleted["deleted_volumes"]:
        lines.append(f"*Deleted Volumes:* {', '.join(deleted['deleted_volumes'])}")

    if deleted["deleted_snapshots"]:
        lines.append(f"*Deleted Snapshots:* {', '.join(deleted['deleted_snapshots'])}")

    if failed.get("failed_deletions"):
        lines.append("*Failed Deletions:*")
        for vol_id, err in failed["failed_deletions"].items():
            lines.append(f"  - {vol_id}: {err}")

    return "\n".join(lines)
