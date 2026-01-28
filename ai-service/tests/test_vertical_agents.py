"""Test Vertical Agents Router and Common Components."""

import pytest
from unittest.mock import patch, MagicMock


class TestActionProposalState:
    """Test ActionProposalState TypedDict."""

    def test_state_creation_minimal(self):
        """Test creating state with minimal required fields."""
        from ai_service.graphs.vertical_agents import ActionProposalState

        state = ActionProposalState(
            event_id="evt-123",
            event_type="sentry.error",
            vertical="release_hygiene",
            urgency="high",
            status="pending",
            confidence=0.85,
            approval_required=True,
            ready_to_execute=False,
        )

        assert state["event_id"] == "evt-123"
        assert state["event_type"] == "sentry.error"
        assert state["confidence"] == 0.85

    def test_state_creation_full(self):
        """Test creating state with all fields."""
        from ai_service.graphs.vertical_agents import ActionProposalState

        state = ActionProposalState(
            event_id="evt-456",
            event_type="stripe.invoice",
            vertical="runway_money",
            urgency="medium",
            status="analyzed",
            analysis={"amount": 1000},
            draft_action={"action_type": "approve", "amount": 1000},
            confidence=0.92,
            event_context={"invoice_id": "inv-123"},
            approval_required=True,
            approval_decision="approved",
            approver_id="user-123",
            rejection_reason=None,
            ready_to_execute=True,
            executed_at="2024-01-15T10:00:00",
            error=None,
        )

        assert state["analysis"]["amount"] == 1000
        assert state["draft_action"]["action_type"] == "approve"
        assert state["approval_decision"] == "approved"


class TestRouteToVertical:
    """Test vertical routing logic."""

    def test_route_sentry_error(self):
        """Test routing sentry.error to release_hygiene."""
        from ai_service.graphs.vertical_agents import route_to_vertical

        vertical = route_to_vertical("sentry.error")
        assert vertical == "release_hygiene"

    def test_route_github_deploy(self):
        """Test routing github.deploy to release_hygiene."""
        from ai_service.graphs.vertical_agents import route_to_vertical

        vertical = route_to_vertical("github.deploy")
        assert vertical == "release_hygiene"

    def test_route_intercom_ticket(self):
        """Test routing intercom.ticket to customer_fire."""
        from ai_service.graphs.vertical_agents import route_to_vertical

        vertical = route_to_vertical("intercom.ticket")
        assert vertical == "customer_fire"

    def test_route_zendesk_escalation(self):
        """Test routing zendesk.escalation to customer_fire."""
        from ai_service.graphs.vertical_agents import route_to_vertical

        vertical = route_to_vertical("zendesk.escalation")
        assert vertical == "customer_fire"

    def test_route_stripe_invoice(self):
        """Test routing stripe.invoice to runway_money."""
        from ai_service.graphs.vertical_agents import route_to_vertical

        vertical = route_to_vertical("stripe.invoice")
        assert vertical == "runway_money"

    def test_route_stripe_payment_failed(self):
        """Test routing stripe.payment_failed to runway_money."""
        from ai_service.graphs.vertical_agents import route_to_vertical

        vertical = route_to_vertical("stripe.payment_failed")
        assert vertical == "runway_money"

    def test_route_github_activity(self):
        """Test routing github.activity to team_pulse."""
        from ai_service.graphs.vertical_agents import route_to_vertical

        vertical = route_to_vertical("github.activity")
        assert vertical == "team_pulse"

    def test_route_github_pr(self):
        """Test routing github.pr to team_pulse."""
        from ai_service.graphs.vertical_agents import route_to_vertical

        vertical = route_to_vertical("github.pr")
        assert vertical == "team_pulse"

    def test_route_with_dict_input(self):
        """Test routing with dict input for backward compatibility."""
        from ai_service.graphs.vertical_agents import route_to_vertical

        vertical = route_to_vertical({"event_type": "sentry.metric"})
        assert vertical == "release_hygiene"

    def test_route_unhandled_event_type(self):
        """Test routing raises ValueError for unhandled event type."""
        from ai_service.graphs.vertical_agents import route_to_vertical

        with pytest.raises(ValueError) as exc_info:
            route_to_vertical("unknown.event")

        assert "No vertical agent for event type: unknown.event" in str(exc_info.value)

    def test_route_unknown_returns_none(self):
        """Test routing returns None for unknown events."""
        from ai_service.graphs.vertical_agents import route_to_vertical

        # This tests the internal behavior when vertical is None
        with pytest.raises(ValueError):
            route_to_vertical("totally.fake.event")


class TestGetVerticalGraph:
    """Test vertical graph factory."""

    def test_get_release_hygiene_graph(self):
        """Test getting release_hygiene graph."""
        from ai_service.graphs.vertical_agents import get_vertical_graph

        graph = get_vertical_graph("release_hygiene")

        assert graph is not None
        # StateGraph is returned (uncompiled), has nodes and edges
        assert hasattr(graph, 'nodes')
        assert hasattr(graph, 'edges')

    def test_get_customer_fire_graph(self):
        """Test getting customer_fire graph."""
        from ai_service.graphs.vertical_agents import get_vertical_graph

        graph = get_vertical_graph("customer_fire")

        assert graph is not None

    def test_get_runway_money_graph(self):
        """Test getting runway_money graph."""
        from ai_service.graphs.vertical_agents import get_vertical_graph

        graph = get_vertical_graph("runway_money")

        assert graph is not None

    def test_get_team_pulse_graph(self):
        """Test getting team_pulse graph."""
        from ai_service.graphs.vertical_agents import get_vertical_graph

        graph = get_vertical_graph("team_pulse")

        assert graph is not None

    def test_get_invalid_vertical(self):
        """Test ValueError for invalid vertical."""
        from ai_service.graphs.vertical_agents import get_vertical_graph

        with pytest.raises(ValueError) as exc_info:
            get_vertical_graph("invalid_vertical")

        assert "No graph factory for vertical: invalid_vertical" in str(exc_info.value)


class TestHumanApprovalNode:
    """Test human approval workflow node."""

    def test_approved_decision(self):
        """Test approved decision sets status to approved."""
        from ai_service.graphs.vertical_agents import human_approval_node

        state = {
            "event_id": "evt-123",
            "status": "pending_approval",
            "approval_decision": "approved",
            "approval_required": True,
            "ready_to_execute": False,
            "draft_action": {"action_type": "notify"},
        }

        result = human_approval_node(state)

        assert result["status"] == "approved"
        assert result["ready_to_execute"] is True

    def test_rejected_decision(self):
        """Test rejected decision sets status to rejected."""
        from ai_service.graphs.vertical_agents import human_approval_node

        state = {
            "event_id": "evt-123",
            "status": "pending_approval",
            "approval_decision": "rejected",
            "approval_required": True,
            "ready_to_execute": False,
            "rejection_reason": "Not a priority",
        }

        result = human_approval_node(state)

        assert result["status"] == "rejected"
        assert result["ready_to_execute"] is False
        assert result["rejection_reason"] == "Not a priority"

    def test_pending_approval_required(self):
        """Test pending status when approval required but no decision."""
        from ai_service.graphs.vertical_agents import human_approval_node

        state = {
            "event_id": "evt-123",
            "status": "drafted",
            "approval_decision": None,
            "approval_required": True,
            "ready_to_execute": False,
            "draft_action": {"action_type": "notify"},
        }

        result = human_approval_node(state)

        assert result["status"] == "pending_approval"
        assert result["ready_to_execute"] is False

    def test_auto_approve_no_requirement(self):
        """Test auto-approve when approval not required."""
        from ai_service.graphs.vertical_agents import human_approval_node

        state = {
            "event_id": "evt-123",
            "status": "drafted",
            "approval_decision": None,
            "approval_required": False,
            "ready_to_execute": False,
            "draft_action": {"action_type": "log"},
        }

        result = human_approval_node(state)

        assert result["status"] == "approved"
        assert result["ready_to_execute"] is True

    def test_command_always_requires_approval(self):
        """Test that command action_type always requires approval."""
        from ai_service.graphs.vertical_agents import human_approval_node

        state = {
            "event_id": "evt-123",
            "status": "drafted",
            "approval_decision": None,
            "approval_required": False,  # Originally not required
            "ready_to_execute": False,
            "draft_action": {"action_type": "command", "command": "rollback"},
        }

        result = human_approval_node(state)

        # Should still be pending because command requires approval
        assert result["status"] == "pending_approval"
        assert result["approval_required"] is True


class TestCreateVerticalAgentGraph:
    """Test create_vertical_agent_graph function."""

    def test_create_with_memory_checkpointer(self):
        """Test creating graph with memory checkpointer."""
        from ai_service.graphs.vertical_agents import create_vertical_agent_graph

        with patch.dict('os.environ', {'USE_POSTGRES_CHECKPOINTER': 'false'}):
            graph = create_vertical_agent_graph("release_hygiene", use_postgres=False)

            assert graph is not None
            assert hasattr(graph, 'ainvoke') or hasattr(graph, 'invoke')

    def test_create_with_postgres_checkpointer(self):
        """Test creating graph with postgres checkpointer (mocked)."""
        from ai_service.graphs.vertical_agents import create_vertical_agent_graph

        with patch('ai_service.graphs.vertical_agents.get_vertical_graph') as mock_get:
            mock_graph = MagicMock()
            mock_get.return_value = mock_graph

            with patch('langgraph.checkpoint.memory.MemorySaver') as mock_memory:
                mock_checkpointer = MagicMock()
                mock_memory.return_value = mock_checkpointer
                mock_graph.compile = MagicMock(return_value=MagicMock())

                graph = create_vertical_agent_graph("team_pulse", use_postgres=True)

                assert graph is not None


class TestVerticalMap:
    """Test vertical mapping completeness."""

    def test_all_release_hygiene_events(self):
        """Test all release hygiene events are mapped."""
        from ai_service.graphs.vertical_agents import route_to_vertical, _VERTICAL_MAP

        expected = ["sentry.error", "sentry.metric", "github.deploy", "github.release"]

        for event_type in expected:
            vertical = route_to_vertical(event_type)
            assert vertical == "release_hygiene", f"Event {event_type} should route to release_hygiene"

    def test_all_customer_fire_events(self):
        """Test all customer fire events are mapped."""
        from ai_service.graphs.vertical_agents import route_to_vertical

        expected = ["intercom.ticket", "intercom.conversation", "zendesk.ticket", "zendesk.escalation"]

        for event_type in expected:
            vertical = route_to_vertical(event_type)
            assert vertical == "customer_fire", f"Event {event_type} should route to customer_fire"

    def test_all_runway_money_events(self):
        """Test all runway money events are mapped."""
        from ai_service.graphs.vertical_agents import route_to_vertical

        expected = ["stripe.invoice", "stripe.payment_failed", "stripe.charge", "hubspot.deal"]

        for event_type in expected:
            vertical = route_to_vertical(event_type)
            assert vertical == "runway_money", f"Event {event_type} should route to runway_money"

    def test_all_team_pulse_events(self):
        """Test all team pulse events are mapped."""
        from ai_service.graphs.vertical_agents import route_to_vertical

        expected = ["github.activity", "github.commit", "github.pr", "slack.message"]

        for event_type in expected:
            vertical = route_to_vertical(event_type)
            assert vertical == "team_pulse", f"Event {event_type} should route to team_pulse"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
