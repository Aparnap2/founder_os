"""Guard Graph for Access Guard Agent.

LangGraph StateGraph for access monitoring and revocation.
"""

import logging
from datetime import datetime
from typing import Optional

from langgraph.graph import StateGraph, END

from ai_service.agents.guard.state import GuardState
from ai_service.agents.guard.nodes import (
    scan_iam_users,
    scan_external_memberships,
    detect_departures,
    detect_stale_users,
    generate_guard_alerts,
    execute_revocation,
    format_guard_report,
)
from ai_service.memory.graph import GraphService
from ai_service.integrations.aws import AWSClient

logger = logging.getLogger(__name__)


def build_guard_graph() -> StateGraph:
    """Build the Access Guard StateGraph.

    Workflow:
        scan_iam -> scan_external -> detect -> [generate_alerts or none] -> revoke -> report -> END

    Returns:
        Compiled StateGraph
    """
    graph = StateGraph(GuardState)

    # Add nodes
    graph.add_node("scan_iam", _scan_iam_node)
    graph.add_node("scan_external", _scan_external_node)
    graph.add_node("detect", _detect_node)
    graph.add_node("generate_alerts", _alerts_node)
    graph.add_node("revoke", _revoke_node)
    graph.add_node("report", _report_node)

    # Set entry point
    graph.set_entry_point("scan_iam")

    # Scan IAM first, then external
    graph.add_edge("scan_iam", "scan_external")
    graph.add_edge("scan_external", "detect")

    # Detect -> Conditional
    graph.add_conditional_edges(
        "detect",
        _has_issues,
        {
            "alerts": "generate_alerts",
            "clean": "report",
        },
    )

    # Alerts -> Revoke (if approved) -> Report
    graph.add_edge("generate_alerts", "revoke")

    # Revoke -> Report
    graph.add_edge("revoke", "report")

    # Clean -> Report
    graph.add_edge("report", END)

    return graph


async def _scan_iam_node(state: GuardState) -> GuardState:
    """Scan IAM users from AWS.

    Uses aws_client from state if provided, otherwise creates a new one.
    Only closes the client if we created it locally.
    """
    aws_client = state.get("aws_client")
    local_aws_client = aws_client is None

    if local_aws_client:
        aws_client = AWSClient()

    try:
        iam_users = await scan_iam_users(aws_client)

        if local_aws_client:
            aws_client.close()

        return {
            **state,
            "iam_users": iam_users,
        }

    except Exception as e:
        logger.error(f"Failed to scan IAM: {e}")
        if local_aws_client:
            aws_client.close()
        return {
            **state,
            "error_message": str(e),
        }


async def _scan_external_node(state: GuardState) -> GuardState:
    """Scan external memberships (Slack/GitHub).

    Returns None for slack_emails and/or github_emails when the
    corresponding client is missing or an exception occurs.
    """
    slack_emails, github_emails = await scan_external_memberships()

    return {
        **state,
        "slack_members": slack_emails or [],
        "github_members": github_emails or [],
    }


def _detect_node(state: GuardState) -> GuardState:
    """Detect departures and stale users."""
    departed = detect_departures(
        iam_users=state.get("iam_users", []),
        slack_emails=state.get("slack_members"),
        github_emails=state.get("github_members"),
    )

    stale = detect_stale_users(
        iam_users=state.get("iam_users", []),
        inactive_days=30,
    )

    return {
        **state,
        "departed_users": departed,
        "stale_users": stale,
        "users_to_revoke": [u["username"] for u in departed],
    }


def _has_issues(state: GuardState) -> str:
    """Check if any access issues were found."""
    has_departed = len(state.get("departed_users", [])) > 0
    has_stale = len(state.get("stale_users", [])) > 0

    if has_departed or has_stale:
        return "alerts"
    return "clean"


async def _alerts_node(state: GuardState) -> GuardState:
    """Generate Slack alerts."""
    alerts = generate_guard_alerts(
        departed_users=state.get("departed_users", []),
        stale_users=state.get("stale_users", []),
        dry_run=state.get("dry_run", True),
    )

    return {
        **state,
        "slack_alerts": alerts,
    }


async def _revoke_node(state: GuardState) -> GuardState:
    """Execute access revocation.

    Uses aws_client from state if provided, otherwise creates a new one.
    Only closes the client if we created it locally.
    """
    aws_client = state.get("aws_client")
    local_aws_client = aws_client is None

    if local_aws_client:
        aws_client = AWSClient()

    users = state.get("users_to_revoke", [])

    # Check if approved
    approved = state.get("dry_run", True) or state.get("approved_for_revocation", False)

    if not approved:
        logger.info("Revocation not approved, skipping")
        if local_aws_client:
            aws_client.close()
        return {
            **state,
            "revoked_users": [],
            "removed_from_groups": {},
            "deleted_access_keys": {},
        }

    try:
        result = await execute_revocation(
            aws_client=aws_client,
            users_to_revoke=users,
            revoke_access_keys=True,
            remove_from_groups=True,
            dry_run=state.get("dry_run", True),
        )

        if local_aws_client:
            aws_client.close()

        return {
            **state,
            **result,
        }

    except Exception as e:
        logger.error(f"Revocation failed: {e}")
        if local_aws_client:
            aws_client.close()
        return {
            **state,
            "error_message": str(e),
        }


async def _report_node(state: GuardState) -> GuardState:
    """Generate final report."""
    report = format_guard_report(
        departed=state.get("departed_users", []),
        stale=state.get("stale_users", []),
        revoked={
            "revoked_users": state.get("revoked_users", []),
            "removed_from_groups": state.get("removed_from_groups", {}),
            "deleted_access_keys": state.get("deleted_access_keys", {}),
        },
        failed=state.get("failed_revocations", {}),
        dry_run=state.get("dry_run", True),
    )

    logger.info(f"Guard report:\n{report}")

    return {
        **state,
        "report": report,
    }


# Convenience function
async def run_guard_scan(
    org_id: str = "default",
    dry_run: bool = True,
    aws_client: Optional[AWSClient] = None,
) -> dict:
    """Run a complete access guard scan.

    Args:
        org_id: Organization ID
        dry_run: If True, simulate without revocation
        aws_client: Optional AWS client

    Returns:
        Final state dict with scan results
    """
    from ai_service.integrations.aws import AWSClient as DefaultAWSClient

    created_aws_client = aws_client is None

    if aws_client is None:
        aws_client = DefaultAWSClient()

    builder = build_guard_graph()
    app = builder.compile()

    initial_state: GuardState = {
        "iam_users": [],
        "slack_members": [],
        "github_members": [],
        "departed_users": [],
        "stale_users": [],
        "users_to_revoke": [],
        "approved_for_revocation": False,
        "approval_action": None,
        "approved_by": None,
        "revoked_users": [],
        "removed_from_groups": {},
        "deleted_access_keys": {},
        "failed_revocations": {},
        "scan_timestamp": "",
        "org_id": org_id,
        "dry_run": dry_run,
        "error_message": None,
        "report": "",
        # Inject aws_client into state
        "aws_client": aws_client,
    }

    try:
        final_state = await app.ainvoke(initial_state)
        return final_state
    finally:
        # Only close if we created the client
        if created_aws_client:
            aws_client.close()
