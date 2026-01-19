"""Hunter Graph for Zombie Hunter Agent.

LangGraph StateGraph for zombie resource scanning and cleanup.
"""

import logging
from datetime import datetime
from typing import Optional

from langgraph.graph import StateGraph, END

from ai_service.agents.hunter.state import HunterState
from ai_service.agents.hunter.nodes import (
    scan_zombies,
    calculate_waste,
    generate_slack_blocks,
    execute_cleanup,
    format_hunter_report,
)
from ai_service.memory.graph import GraphService
from ai_service.integrations.aws import AWSClient

logger = logging.getLogger(__name__)


def build_hunter_graph() -> StateGraph:
    """Build the Zombie Hunter StateGraph.

    Workflow:
        scan -> calculate -> [generate_blocks or skip] -> cleanup -> END

    Returns:
        Compiled StateGraph
    """
    graph = StateGraph(HunterState)

    # Add nodes
    graph.add_node("scan", _scan_node)
    graph.add_node("calculate", _calculate_node)
    graph.add_node("generate_blocks", _blocks_node)
    graph.add_node("skip", _skip_node)
    graph.add_node("cleanup", _cleanup_node)
    graph.add_node("report", _report_node)

    # Set entry point
    graph.set_entry_point("scan")

    # Scan -> Calculate
    graph.add_edge("scan", "calculate")

    # Calculate -> Conditional (check if zombies found)
    graph.add_conditional_edges(
        "calculate",
        _has_zombies,
        {
            "cleanup": "cleanup",
            "skip": "skip",
        },
    )

    # Both paths lead to report (cleanup may be skipped if approved=False)
    graph.add_edge("cleanup", "report")
    graph.add_edge("skip", "report")

    # Report leads to END
    graph.add_edge("report", END)

    return graph


async def _scan_node(state: HunterState) -> HunterState:
    """Scan for zombie resources."""
    aws_client = AWSClient()

    try:
        scan_result = await scan_zombies(aws_client)
        aws_client.close()

        return {
            **state,
            **scan_result,
            "scan_timestamp": datetime.utcnow().isoformat(),
        }

    except Exception as e:
        logger.error(f"Zombie scan failed: {e}")
        aws_client.close()
        return {
            **state,
            "error_message": str(e),
        }


def _calculate_node(state: HunterState) -> HunterState:
    """Calculate waste from scan results."""
    waste = calculate_waste(
        zombie_volumes=state.get("zombie_volumes", []),
        zombie_snapshots=state.get("zombie_snapshots", []),
    )

    return {
        **state,
        "volumes_to_delete": [v["id"] for v in state.get("zombie_volumes", [])],
        "snapshots_to_delete": [s["id"] for s in state.get("zombie_snapshots", [])],
        "total_monthly_waste": waste["total_monthly_waste"],
    }


def _has_zombies(state: HunterState) -> str:
    """Check if any zombies were found."""
    has_volumes = len(state.get("volumes_to_delete", [])) > 0
    has_snapshots = len(state.get("snapshots_to_delete", [])) > 0

    if has_volumes or has_snapshots:
        return "cleanup"
    return "skip"


async def _blocks_node(state: HunterState) -> HunterState:
    """Generate Slack blocks for approval."""
    waste = calculate_waste(
        zombie_volumes=state.get("zombie_volumes", []),
        zombie_snapshots=state.get("zombie_snapshots", []),
    )

    blocks = generate_slack_blocks(
        zombie_volumes=state.get("zombie_volumes", []),
        zombie_snapshots=state.get("zombie_snapshots", []),
        waste=waste,
        dry_run=state.get("dry_run", True),
    )

    return {
        **state,
        "slack_blocks": blocks,
    }


def _skip_node(state: HunterState) -> HunterState:
    """Handle case with no zombies."""
    return {
        **state,
        "deleted_volumes": [],
        "deleted_snapshots": [],
        "failed_deletions": {},
        "failed_snapshot_deletions": {},
        "monthly_savings": 0.0,
    }


async def _cleanup_node(state: HunterState) -> HunterState:
    """Execute cleanup if approved."""
    aws_client = AWSClient()

    volumes = state.get("volumes_to_delete", [])
    snapshots = state.get("snapshots_to_delete", [])

    # Check if approved (either auto-approved for dry_run or via Slack)
    approved = state.get("dry_run", True) or state.get("approved_for_deletion", False)

    if not approved:
        logger.info("Cleanup not approved, skipping")
        aws_client.close()
        return {
            **state,
            "deleted_volumes": [],
            "deleted_snapshots": [],
        }

    try:
        result = await execute_cleanup(
            aws_client=aws_client,
            volumes_to_delete=volumes,
            snapshots_to_delete=snapshots,
            dry_run=state.get("dry_run", True),
        )

        aws_client.close()

        return {
            **state,
            **result,
            "monthly_savings": result["monthly_savings"],
        }

    except Exception as e:
        logger.error(f"Cleanup failed: {e}")
        aws_client.close()
        return {
            **state,
            "error_message": str(e),
        }


async def _report_node(state: HunterState) -> HunterState:
    """Generate final report."""
    waste = calculate_waste(
        zombie_volumes=state.get("zombie_volumes", []),
        zombie_snapshots=state.get("zombie_snapshots", []),
    )

    deleted = {
        "deleted_volumes": state.get("deleted_volumes", []),
        "deleted_snapshots": state.get("deleted_snapshots", []),
    }
    failed = {
        "failed_deletions": state.get("failed_deletions", {}),
        "failed_snapshot_deletions": state.get("failed_snapshot_deletions", {}),
    }

    report = format_hunter_report(
        waste=waste,
        deleted=deleted,
        failed=failed,
        dry_run=state.get("dry_run", True),
    )

    logger.info(f"Hunter report:\n{report}")

    return {
        **state,
        "report": report,
    }


# Convenience function
async def run_hunter_scan(
    org_id: str = "default",
    dry_run: bool = True,
    aws_client: Optional[AWSClient] = None,
) -> dict:
    """Run a complete zombie scan.

    Args:
        org_id: Organization ID
        dry_run: If True, simulate without deletion
        aws_client: Optional AWS client

    Returns:
        Final state dict with scan results
    """
    from ai_service.integrations.aws import AWSClient as DefaultAWSClient

    if aws_client is None:
        aws_client = DefaultAWSClient()

    builder = build_hunter_graph()
    app = builder.compile()

    initial_state: HunterState = {
        "zombie_volumes": [],
        "zombie_snapshots": [],
        "total_monthly_waste": 0.0,
        "volumes_to_delete": [],
        "snapshots_to_delete": [],
        "approved_for_deletion": False,
        "approval_action": None,
        "approved_by": None,
        "deleted_volumes": [],
        "failed_deletions": {},
        "deleted_snapshots": [],
        "failed_snapshot_deletions": {},
        "monthly_savings": 0.0,
        "scan_timestamp": "",
        "org_id": org_id,
        "dry_run": dry_run,
        "error_message": None,
        "report": "",
    }

    try:
        final_state = await app.ainvoke(initial_state)
        return final_state
    finally:
        aws_client.close()
