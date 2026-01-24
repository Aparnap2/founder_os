"""Watchman Nodes for Night Watchman Agent.

Contains the core logic nodes for:
- context_gather: Collect activity context from graph
- check_activity: Determine if team is active
- decide_shutdown: Make shutdown decision
- execute_shutdown: Stop staging instances
"""

import logging
from datetime import datetime, timedelta
from typing import Optional

from ai_service.agents.watchman.state import WatchmanState
from ai_service.memory.graph import GraphService

logger = logging.getLogger(__name__)


async def gather_context(
    graph: GraphService,
    org_id: str,
    minutes_active: int = 30,
) -> dict:
    """Gather activity context from Neo4j graph.

    Args:
        graph: GraphService instance
        org_id: Organization ID
        minutes_active: Look back period for activity

    Returns:
        Dict with active_developers, last_commit, urgent_tickets, etc.
        Includes "error": True and "error_message" on failure.
    """
    context = {
        "active_developers": 0,
        "last_commit_time": None,
        "urgent_tickets_count": 0,
        "urgent_ticket_details": [],
        "staging_instance_ids": [],
        "staging_instances_running": 0,
        "check_timestamp": datetime.utcnow(),
        "org_id": org_id,
        "error": False,
        "error_message": None,
    }

    try:
        # Check active developers (commits in last N minutes)
        active_count = await graph.get_active_developer_count(minutes=minutes_active)
        context["active_developers"] = active_count

        # Get active developer details
        if active_count > 0:
            developers = await graph.get_active_developers(minutes=minutes_active)
            if developers:
                context["last_commit_time"] = developers[0].get("commit_time")

        # Get urgent tickets
        urgent_tickets = await graph.get_urgent_tickets()
        context["urgent_tickets_count"] = len(urgent_tickets)
        context["urgent_ticket_details"] = urgent_tickets

        # Get staging instances
        instances = await graph.get_managed_instances(env="staging")
        context["staging_instance_ids"] = [i["id"] for i in instances]
        context["staging_instances_running"] = len(
            [i for i in instances if i.get("state") == "running"]
        )

        logger.info(
            f"Watchman context: {active_count} active devs, "
            f"{len(urgent_tickets)} urgent tickets, "
            f"{context['staging_instances_running']} running staging instances"
        )

    except Exception as e:
        logger.error(f"Failed to gather watchman context: {e}")
        context["error"] = True
        context["error_message"] = str(e)
        # Re-raise to allow upstream handling
        raise

    return context


async def check_activity(
    active_developers: int,
    urgent_tickets_count: int,
    active_threshold: int = 0,
    urgent_threshold: int = 0,
) -> tuple[bool, str]:
    """Check if team is active based on context.

    Args:
        active_developers: Number of developers with recent commits
        urgent_tickets_count: Number of urgent/in-progress tickets
        active_threshold: Min developers to consider team active
        urgent_threshold: Min urgent tickets to consider team active

    Returns:
        Tuple of (is_active, reason)
    """
    if active_developers > active_threshold:
        return True, f"{active_developers} developers with recent commits"

    if urgent_tickets_count > urgent_threshold:
        return True, f"{urgent_tickets_count} urgent tickets in progress"

    return False, "No team activity detected"


async def should_shutdown(
    context: dict,
    quiet_hours_start: int = 20,  # 8 PM
    quiet_hours_end: int = 8,  # 8 AM
    active_threshold: int = 0,
    urgent_threshold: int = 0,
) -> tuple[bool, str]:
    """Determine if staging instances should be shutdown.

    Decision logic:
    - If team is active (commits or urgent tickets), DON'T shutdown
    - If team is offline AND within quiet hours, DO shutdown
    - If team is offline but outside quiet hours, DON'T shutdown

    Args:
        context: Activity context from graph
        quiet_hours_start: Hour when quiet period starts (24h format)
        quiet_hours_end: Hour when quiet period ends
        active_threshold: Min developers to keep instances running
        urgent_threshold: Min urgent tickets to keep instances running

    Returns:
        Tuple of (should_shutdown, reason)
    """
    now = datetime.utcnow()
    current_hour = now.hour

    # Check team activity
    is_active, activity_reason = await check_activity(
        active_developers=context["active_developers"],
        urgent_tickets_count=context["urgent_tickets_count"],
        active_threshold=active_threshold,
        urgent_threshold=urgent_threshold,
    )

    if is_active:
        return False, f"Team active: {activity_reason}"

    # Check if within quiet hours
    if quiet_hours_start < 24:
        # Handle overnight quiet hours (e.g., 20:00 to 08:00)
        if quiet_hours_start > quiet_hours_end:
            is_quiet_hours = current_hour >= quiet_hours_start or current_hour < quiet_hours_end
        else:
            is_quiet_hours = quiet_hours_start <= current_hour < quiet_hours_end

        if is_quiet_hours:
            return True, f"Quiet hours ({quiet_hours_start}:00-{quiet_hours_end}:00), team offline"
        else:
            return False, "Team offline but outside quiet hours"

    # If no quiet hours configured (quiet_hours_start >= 24), always shutdown when offline
    return True, "Team offline, no quiet hours configured"


async def execute_shutdown(
    context: dict,
    aws_client,
    dry_run: bool = True,
) -> dict:
    """Execute staging instance shutdown.

    Args:
        context: Watchman context with instance IDs
        aws_client: AWS client for EC2 operations
        dry_run: If True, simulate without actual action

    Returns:
        Dict with stopped_instances, skipped_instances, error
    """
    result = {
        "stopped_instances": [],
        "skipped_instances": [],
        "error_message": None,
        "shutdown_time": datetime.utcnow(),
    }

    instance_ids = context.get("staging_instance_ids", [])

    if not instance_ids:
        logger.info("No staging instances to shutdown")
        return result

    if dry_run:
        logger.info(f"[DRY RUN] Would shutdown {len(instance_ids)} instances: {instance_ids}")
        result["stopped_instances"] = instance_ids
        return result

    try:
        response = await aws_client.stop_instances(
            instance_ids=instance_ids,
            force=True,  # Force stop for faster shutdown
            dry_run=False,
        )

        result["stopped_instances"] = response.get("stopped", [])

        # Check for any instances that weren't stopped
        for instance_id in instance_ids:
            if instance_id not in result["stopped_instances"]:
                result["skipped_instances"].append(instance_id)

        logger.info(f"Shutdown {len(result['stopped_instances'])} staging instances")

    except Exception as e:
        error_msg = f"Failed to shutdown instances: {e}"
        logger.error(error_msg)
        result["error_message"] = error_msg
        # Add failed instances to skipped list
        result["skipped_instances"] = instance_ids

    return result


async def format_watchman_report(
    context: dict,
    decision: tuple[bool, str],
    result: dict,
    dry_run: bool = True,
) -> str:
    """Format a report for Slack/notification.

    Args:
        context: Watchman activity context
        decision: (should_shutdown, reason)
        result: Shutdown execution result
        dry_run: Whether this was a dry run

    Returns:
        Formatted report string
    """
    mode = "DRY RUN" if dry_run else "LIVE"

    lines = [
        f"🌙 *Night Watchman Report* ({mode})",
        f"_{context['check_timestamp'].strftime('%Y-%m-%d %H:%M UTC')}_",
        "",
        "*Activity Context*",
        f"• Active developers: {context['active_developers']}",
        f"• Urgent tickets: {context['urgent_tickets_count']}",
        f"• Running staging instances: {context['staging_instances_running']}",
        "",
        "*Decision*",
        f"• {'⛔ SHUTDOWN' if decision[0] else '✅ KEEP RUNNING'}",
        f"• Reason: {decision[1]}",
        "",
    ]

    if result["stopped_instances"]:
        lines.extend([
            "*Stopped Instances*",
            f"• {', '.join(result['stopped_instances'])}",
            "",
        ])

    if result["skipped_instances"]:
        lines.extend([
            "*Skipped Instances*",
            f"• {', '.join(result['skipped_instances'])}",
            "",
        ])

    if result["error_message"]:
        lines.extend([
            "*Errors*",
            f"• {result['error_message']}",
        ])

    return "\n".join(lines)
