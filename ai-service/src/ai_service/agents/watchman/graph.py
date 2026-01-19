"""Watchman Graph for Night Watchman Agent.

LangGraph StateGraph for the Night Watchman workflow that:
1. Gathers activity context from Neo4j
2. Decides whether to shutdown staging instances
3. Executes shutdown via AWS
4. Reports results
"""

import logging
from datetime import datetime
from typing import Optional

from langgraph.graph import StateGraph, END

from ai_service.agents.watchman.state import WatchmanState
from ai_service.agents.watchman.nodes import (
    gather_context,
    should_shutdown,
    execute_shutdown,
    format_watchman_report,
)
from ai_service.memory.graph import GraphService
from ai_service.integrations.aws import AWSClient

logger = logging.getLogger(__name__)


def build_watchman_graph() -> StateGraph:
    """Build the Night Watchman StateGraph.

    Workflow:
        gather_context -> decide -> [execute_shutdown or skip] -> report -> END

    Returns:
        Compiled StateGraph
    """
    graph = StateGraph(WatchmanState)

    # Add nodes
    graph.add_node("gather_context", _gather_context_node)
    graph.add_node("decide", _decide_node)
    graph.add_node("execute_shutdown", _execute_node)
    graph.add_node("skip_shutdown", _skip_node)
    graph.add_node("report", _report_node)

    # Set entry point
    graph.set_entry_point("gather_context")

    # Add edges
    graph.add_edge("gather_context", "decide")

    # Conditional: execute or skip based on decision
    graph.add_conditional_edges(
        "decide",
        _should_execute,
        {
            "execute": "execute_shutdown",
            "skip": "skip_shutdown",
        },
    )

    # Both paths lead to report
    graph.add_edge("execute_shutdown", "report")
    graph.add_edge("skip_shutdown", "report")

    # Report leads to END
    graph.add_edge("report", END)

    return graph


async def _gather_context_node(state: WatchmanState) -> WatchmanState:
    """Gather context from graph database.

    Uses graph from state if provided, otherwise creates a new one.
    Only closes the graph if we created it locally.
    """
    org_id = state.get("org_id", "default")

    # Check if graph was provided in state
    graph = state.get("graph")
    local_graph = graph is None

    if local_graph:
        graph = GraphService()

    try:
        context = await gather_context(
            graph=graph,
            org_id=org_id,
            minutes_active=30,
        )

        if local_graph:
            await graph.close()

        return {
            **state,
            **context,
            "check_timestamp": datetime.utcnow(),
        }

    except Exception as e:
        logger.error(f"Failed to gather context: {e}")
        if local_graph:
            await graph.close()
        return {
            **state,
            "error_message": f"Context gathering failed: {str(e)}",
            "check_timestamp": datetime.utcnow(),
        }


async def _decide_node(state: WatchmanState) -> WatchmanState:
    """Make shutdown decision."""
    # Use environment config for thresholds
    import os
    quiet_hours_start = int(os.getenv("WATCHMAN_QUIET_START", "20"))
    quiet_hours_end = int(os.getenv("WATCHMAN_QUIET_END", "8"))

    should, reason = await should_shutdown(
        context={
            "active_developers": state["active_developers"],
            "urgent_tickets_count": state["urgent_tickets_count"],
            "staging_instance_ids": state["staging_instance_ids"],
            "staging_instances_running": state["staging_instances_running"],
        },
        quiet_hours_start=quiet_hours_start,
        quiet_hours_end=quiet_hours_end,
    )

    return {
        **state,
        "should_shutdown": should,
        "shutdown_reason": reason,
    }


def _should_execute(state: WatchmanState) -> str:
    """Determine next node based on decision."""
    return "execute" if state["should_shutdown"] else "skip"


async def _execute_node(state: WatchmanState) -> WatchmanState:
    """Execute shutdown and return result.

    Uses aws_client from state if provided, otherwise creates a new one.
    Only closes the client if we created it locally.
    """
    # Check if aws_client was provided in state
    aws_client = state.get("aws_client")
    local_aws_client = aws_client is None

    if local_aws_client:
        aws_client = AWSClient()

    try:
        result = await execute_shutdown(
            context={
                "staging_instance_ids": state["staging_instance_ids"],
            },
            aws_client=aws_client,
            dry_run=state.get("dry_run", True),
        )

        if local_aws_client:
            aws_client.close()

        return {
            **state,
            **result,
            "stopped_instances": result.get("stopped_instances", []),
            "skipped_instances": result.get("skipped_instances", []),
            "shutdown_time": result.get("shutdown_time"),
        }

    except Exception as e:
        logger.error(f"Shutdown execution failed: {e}")
        if local_aws_client:
            aws_client.close()
        return {
            **state,
            "error_message": str(e),
            "stopped_instances": [],
            "skipped_instances": state.get("staging_instance_ids", []),
        }


async def _skip_node(state: WatchmanState) -> WatchmanState:
    """Handle skip case - no shutdown."""
    return {
        **state,
        "stopped_instances": [],
        "skipped_instances": state.get("staging_instance_ids", []),
        "shutdown_reason": state.get("shutdown_reason", "Skipped"),
    }


async def _report_node(state: WatchmanState) -> WatchmanState:
    """Generate and log report."""
    decision = (state.get("should_shutdown", False), state.get("shutdown_reason", ""))
    result = {
        "stopped_instances": state.get("stopped_instances", []),
        "skipped_instances": state.get("skipped_instances", []),
        "error_message": state.get("error_message"),
        "shutdown_time": state.get("shutdown_time"),
    }

    report = await format_watchman_report(
        context=state,
        decision=decision,
        result=result,
        dry_run=state.get("dry_run", True),
    )

    logger.info(f"Watchman report:\n{report}")

    return {
        **state,
        "report": report,
    }


# Convenience function to run the full workflow
async def run_watchman_check(
    org_id: str = "default",
    dry_run: bool = True,
    aws_client: Optional[AWSClient] = None,
    graph: Optional[GraphService] = None,
) -> dict:
    """Run a complete Night Watchman check.

    Args:
        org_id: Organization ID
        dry_run: If True, simulate without actual shutdown
        aws_client: Optional AWS client (created if not provided)
        graph: Optional GraphService (created if not provided)

    Returns:
        Final state dict with decision and results
    """
    from ai_service.memory.graph import GraphService as DefaultGraphService
    from ai_service.integrations.aws import AWSClient as DefaultAWSClient

    # Track ownership of clients
    created_graph = graph is None
    created_aws_client = aws_client is None

    # Use provided clients or create defaults
    if graph is None:
        graph = DefaultGraphService()
    if aws_client is None:
        aws_client = DefaultAWSClient()

    # Build and run graph
    builder = build_watchman_graph()
    app = builder.compile()

    initial_state: WatchmanState = {
        "active_developers": 0,
        "last_commit_time": None,
        "urgent_tickets_count": 0,
        "urgent_ticket_details": [],
        "staging_instance_ids": [],
        "staging_instances_running": 0,
        "should_shutdown": False,
        "shutdown_reason": "",
        "dry_run": dry_run,
        "stopped_instances": [],
        "skipped_instances": [],
        "shutdown_time": None,
        "error_message": None,
        "check_timestamp": datetime.utcnow(),
        "org_id": org_id,
        "report": "",
        # Inject clients into state
        "graph": graph,
        "aws_client": aws_client,
    }

    try:
        final_state = await app.ainvoke(initial_state)
        return final_state
    finally:
        # Only close clients we created
        if created_graph:
            await graph.close()
        if created_aws_client:
            aws_client.close()
