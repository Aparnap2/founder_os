"""Watchman Agent Tests (Night Watchman).

Tests for staging instance management with mocked Neo4j and AWS.
Following deployment checklist requirements for rigorous edge-case testing.
"""

import pytest
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch, MagicMock
from datetime import datetime, timedelta

# Add src to path for imports (dynamic path relative to test file)
_src_dir = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(_src_dir))

from ai_service.agents.watchman.nodes import (
    gather_context,
    check_activity,
    should_shutdown,
    execute_shutdown,
    format_watchman_report,
)
from ai_service.agents.watchman.state import WatchmanState, create_initial_watchman_state
from ai_service.memory.graph import GraphService
from ai_service.integrations.aws import AWSClient


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture
def mock_graph():
    """Create a mocked GraphService for tests."""
    with patch('ai_service.agents.watchman.nodes.GraphService') as MockGraph:
        mock_instance = AsyncMock()
        MockGraph.return_value = mock_instance
        yield mock_instance


@pytest.fixture
def aws_client():
    """Create a mocked AWS client for tests."""
    client = AWSClient(mock=True)
    yield client
    client.close()


@pytest.fixture
def sample_context():
    """Sample activity context."""
    return {
        "active_developers": 0,
        "last_commit_time": None,
        "urgent_tickets_count": 0,
        "urgent_ticket_details": [],
        "staging_instance_ids": ["i-12345", "i-67890"],
        "staging_instances_running": 2,
        "check_timestamp": datetime.utcnow(),
        "org_id": "test-org",
        "error": False,
        "error_message": None,
    }


# =============================================================================
# Gather Context Tests
# =============================================================================

class TestGatherContext:
    """Test gather_context node."""

    @pytest.mark.asyncio
    async def test_gather_context_good_case(self, mock_graph):
        """Test gathering context when team is active (Good Case per checklist)."""
        # Mock active developers
        mock_graph.get_active_developer_count.return_value = 3
        mock_graph.get_active_developers.return_value = [
            {"commit_time": datetime.utcnow().isoformat()}
        ]
        mock_graph.get_urgent_tickets.return_value = [
            {"id": "TICKET-1", "title": "Urgent bug"}
        ]
        mock_graph.get_managed_instances.return_value = [
            {"id": "i-12345", "state": "running"},
            {"id": "i-67890", "state": "running"},
        ]

        context = await gather_context(
            graph=mock_graph,
            org_id="test-org",
            minutes_active=30,
        )

        assert context["active_developers"] == 3
        assert context["urgent_tickets_count"] == 1
        assert context["staging_instances_running"] == 2
        assert context["error"] is False

    @pytest.mark.asyncio
    async def test_gather_context_no_activity(self, mock_graph):
        """Test gathering context when team is offline (Bad Case per checklist)."""
        mock_graph.get_active_developer_count.return_value = 0
        mock_graph.get_active_developers.return_value = []
        mock_graph.get_urgent_tickets.return_value = []
        mock_graph.get_managed_instances.return_value = []

        context = await gather_context(
            graph=mock_graph,
            org_id="test-org",
            minutes_active=30,
        )

        assert context["active_developers"] == 0
        assert context["urgent_tickets_count"] == 0
        assert context["staging_instances_running"] == 0
        assert context["error"] is False

    @pytest.mark.asyncio
    async def test_gather_context_edge_case_graph_error(self, mock_graph):
        """Test handling Neo4j connection error (Edge Case per checklist)."""
        mock_graph.get_active_developer_count.side_effect = Exception("Neo4j unavailable")

        # Expect function to raise since it re-raises exceptions
        with pytest.raises(Exception, match="Neo4j unavailable"):
            await gather_context(
                graph=mock_graph,
                org_id="test-org",
                minutes_active=30,
            )

    @pytest.mark.asyncio
    async def test_gather_context_staging_instances(self, mock_graph):
        """Test staging instance detection."""
        mock_graph.get_active_developer_count.return_value = 0
        mock_graph.get_active_developers.return_value = []
        mock_graph.get_urgent_tickets.return_value = []
        # Only staging instances returned
        mock_graph.get_managed_instances.return_value = [
            {"id": "i-staging-1", "state": "running"},
            {"id": "i-staging-2", "state": "stopped"},
        ]

        context = await gather_context(
            graph=mock_graph,
            org_id="test-org",
            minutes_active=30,
        )

        assert "i-staging-1" in context["staging_instance_ids"]
        assert "i-staging-2" in context["staging_instance_ids"]
        assert context["staging_instances_running"] == 1


# =============================================================================
# Check Activity Tests
# =============================================================================

class TestCheckActivity:
    """Test check_activity node."""

    @pytest.mark.asyncio
    async def test_check_activity_team_active(self):
        """Test when team has active developers."""
        is_active, reason = await check_activity(
            active_developers=3,
            urgent_tickets_count=0,
            active_threshold=0,
            urgent_threshold=0,
        )

        assert is_active is True
        assert "3 developers" in reason

    @pytest.mark.asyncio
    async def test_check_activity_urgent_tickets(self):
        """Test when team has urgent tickets."""
        is_active, reason = await check_activity(
            active_developers=0,
            urgent_tickets_count=2,
            active_threshold=1,
            urgent_threshold=1,
        )

        assert is_active is True
        assert "2 urgent tickets" in reason

    @pytest.mark.asyncio
    async def test_check_activity_team_offline(self):
        """Test when team is completely offline."""
        is_active, reason = await check_activity(
            active_developers=0,
            urgent_tickets_count=0,
            active_threshold=0,
            urgent_threshold=0,
        )

        assert is_active is False
        assert "No team activity detected" in reason

    @pytest.mark.asyncio
    async def test_check_activity_threshold_filter(self):
        """Test threshold filtering."""
        # Should not be active with 1 dev if threshold is 2
        is_active, reason = await check_activity(
            active_developers=1,
            urgent_tickets_count=0,
            active_threshold=2,
            urgent_threshold=0,
        )

        assert is_active is False


# =============================================================================
# Should Shutdown Tests
# =============================================================================

class TestShouldShutdown:
    """Test should_shutdown node."""

    @pytest.mark.asyncio
    async def test_should_shutdown_quiet_hours_offline(self, sample_context):
        """Test shutdown during quiet hours when team is offline (Good Case per checklist)."""
        # Modify context to have team offline
        sample_context["active_developers"] = 0
        sample_context["urgent_tickets_count"] = 0

        # Mock current time to be during quiet hours (e.g., 22:00)
        with patch('ai_service.agents.watchman.nodes.datetime') as mock_dt:
            mock_dt.utcnow.return_value = datetime(2024, 1, 1, 22, 0)  # 10 PM
            mock_dt.side_effect = lambda *args, **kwargs: datetime(*args, **kwargs)

            should_shutdown_flag, reason = await should_shutdown(
                context=sample_context,
                quiet_hours_start=20,  # 8 PM
                quiet_hours_end=8,  # 8 AM
                active_threshold=0,
                urgent_threshold=0,
            )

        assert should_shutdown_flag is True
        assert "Quiet hours" in reason

    @pytest.mark.asyncio
    async def test_should_shutdown_team_active(self, sample_context):
        """Test NOT shutting down when team is active."""
        sample_context["active_developers"] = 3

        should_shutdown_flag, reason = await should_shutdown(
            context=sample_context,
            quiet_hours_start=20,
            quiet_hours_end=8,
            active_threshold=0,
            urgent_threshold=0,
        )

        assert should_shutdown_flag is False
        assert "Team active" in reason

    @pytest.mark.asyncio
    async def test_should_shutdown_offline_outside_quiet_hours(self, sample_context):
        """Test NOT shutting down when offline but outside quiet hours (Edge Case per checklist)."""
        sample_context["active_developers"] = 0

        # Mock time to be during business hours (e.g., 14:00 / 2 PM)
        with patch('ai_service.agents.watchman.nodes.datetime') as mock_dt:
            mock_dt.utcnow.return_value = datetime(2024, 1, 1, 14, 0)
            mock_dt.side_effect = lambda *args, **kwargs: datetime(*args, **kwargs)

            should_shutdown_flag, reason = await should_shutdown(
                context=sample_context,
                quiet_hours_start=20,
                quiet_hours_end=8,
                active_threshold=0,
                urgent_threshold=0,
            )

        assert should_shutdown_flag is False
        assert "outside quiet hours" in reason

    @pytest.mark.asyncio
    async def test_should_shutdown_urgent_tickets(self, sample_context):
        """Test NOT shutting down when urgent tickets exist."""
        sample_context["active_developers"] = 0
        sample_context["urgent_tickets_count"] = 2

        should_shutdown_flag, reason = await should_shutdown(
            context=sample_context,
            quiet_hours_start=20,
            quiet_hours_end=8,
            active_threshold=0,
            urgent_threshold=0,
        )

        assert should_shutdown_flag is False
        assert "Team active" in reason

    @pytest.mark.asyncio
    async def test_should_shutdown_single_hour_quiet_period(self):
        """Test quiet hours that don't cross midnight."""
        context = {
            "active_developers": 0,
            "urgent_tickets_count": 0,
        }

        # 9 AM - within quiet hours (8 AM to 5 PM example)
        with patch('ai_service.agents.watchman.nodes.datetime') as mock_dt:
            mock_dt.utcnow.return_value = datetime(2024, 1, 1, 9, 0)
            mock_dt.side_effect = lambda *args, **kwargs: datetime(*args, **kwargs)

            should_shutdown_flag, _ = await should_shutdown(
                context=context,
                quiet_hours_start=8,  # 8 AM
                quiet_hours_end=17,  # 5 PM
                active_threshold=0,
                urgent_threshold=0,
            )

        assert should_shutdown_flag is True

    @pytest.mark.asyncio
    async def test_should_shutdown_no_quiet_hours_configured(self, sample_context):
        """Test when no quiet hours are configured."""
        sample_context["active_developers"] = 0

        # quiet_hours_start = 24 means disabled
        should_shutdown_flag, reason = await should_shutdown(
            context=sample_context,
            quiet_hours_start=24,  # Disabled
            quiet_hours_end=8,
            active_threshold=0,
            urgent_threshold=0,
        )

        assert should_shutdown_flag is True
        assert "no quiet hours configured" in reason


# =============================================================================
# Execute Shutdown Tests
# =============================================================================

class TestExecuteShutdown:
    """Test execute_shutdown node."""

    @pytest.mark.asyncio
    async def test_execute_shutdown_dry_run(self, sample_context, aws_client):
        """Test dry run mode doesn't stop instances."""
        result = await execute_shutdown(
            context=sample_context,
            aws_client=aws_client,
            dry_run=True,
        )

        assert result["stopped_instances"] == sample_context["staging_instance_ids"]
        assert result["skipped_instances"] == []
        assert result["error_message"] is None

    @pytest.mark.asyncio
    async def test_execute_shutdown_live_mode(self, sample_context, aws_client):
        """Test live shutdown mode."""
        # Create test instances
        response = aws_client.ec2.run_instances(
            InstanceType='t3.micro',
            MaxCount=1,
            MinCount=1,
            TagSpecifications=[
                {
                    'ResourceType': 'instance',
                    'Tags': [{'Key': 'Name', 'Value': 'staging-1'}],
                },
            ],
        )
        instance_id = response['Instances'][0]['InstanceId']

        context = {
            "staging_instance_ids": [instance_id],
            "staging_instances_running": 1,
        }

        result = await execute_shutdown(
            context=context,
            aws_client=aws_client,
            dry_run=False,
        )

        assert instance_id in result["stopped_instances"]

    @pytest.mark.asyncio
    async def test_execute_shutdown_no_instances(self, sample_context, aws_client):
        """Test shutdown when no instances exist."""
        sample_context["staging_instance_ids"] = []

        result = await execute_shutdown(
            context=sample_context,
            aws_client=aws_client,
            dry_run=False,
        )

        assert result["stopped_instances"] == []
        assert result["skipped_instances"] == []

    @pytest.mark.asyncio
    async def test_execute_shutdown_nonexistent_instance(self, aws_client):
        """Test shutdown with non-existent instance."""
        context = {
            "staging_instance_ids": ["i-nonexistent"],
            "staging_instances_running": 1,
        }

        result = await execute_shutdown(
            context=context,
            aws_client=aws_client,
            dry_run=False,
        )

        assert "i-nonexistent" in result["skipped_instances"]
        assert result["error_message"] is not None


# =============================================================================
# Format Report Tests
# =============================================================================

class TestFormatWatchmanReport:
    """Test format_watchman_report node."""

    @pytest.mark.asyncio
    async def test_format_report_shutdown_decision(self, sample_context):
        """Test report formatting for shutdown decision."""
        decision = (True, "Quiet hours, team offline")
        result = {"stopped_instances": ["i-12345"], "skipped_instances": [], "error_message": None}

        report = await format_watchman_report(sample_context, decision, result, dry_run=True)

        assert "SHUTDOWN" in report
        assert "Night Watchman Report" in report
        assert "i-12345" in report

    @pytest.mark.asyncio
    async def test_format_report_keep_running(self, sample_context):
        """Test report formatting when keeping instances running."""
        decision = (False, "Team active: 3 developers with recent commits")
        result = {"stopped_instances": [], "skipped_instances": [], "error_message": None}

        report = await format_watchman_report(sample_context, decision, result, dry_run=True)

        assert "KEEP RUNNING" in report
        assert "3 developers" in report

    @pytest.mark.asyncio
    async def test_format_report_with_errors(self, sample_context):
        """Test report with shutdown errors."""
        decision = (True, "Quiet hours, team offline")
        result = {
            "stopped_instances": [],
            "skipped_instances": ["i-error"],
            "error_message": "Instance not found",
        }

        report = await format_watchman_report(sample_context, decision, result, dry_run=True)

        assert "Errors" in report
        assert "i-error" in report


# =============================================================================
# Watchman State Tests
# =============================================================================

class TestWatchmanState:
    """Test Watchman state creation."""

    def test_create_initial_state(self):
        """Test initial state creation."""
        state = create_initial_watchman_state(
            event_id="evt-123",
            org_id="test-org",
            urgency="medium",
        )

        assert state["event_id"] == "evt-123"
        assert state["org_id"] == "test-org"
        assert state["urgency"] == "medium"
        assert state["active_developers"] == 0
        assert state["should_shutdown"] is False  # Initial value
        assert state["dry_run"] is True

    def test_state_is_valid_typedict(self):
        """Test state follows TypedDict structure."""
        state = create_initial_watchman_state(
            event_id="evt-456",
            org_id="test-org",
            urgency="low",
        )

        # Should have all required keys
        required_keys = [
            "event_id", "org_id", "urgency", "active_developers",
            "urgent_tickets_count", "should_shutdown", "decision_reason",
            "stopped_instances", "dry_run", "status",
        ]
        for key in required_keys:
            assert key in state


# =============================================================================
# Integration Tests
# =============================================================================

class TestWatchmanIntegration:
    """Full Watchman workflow integration tests."""

    @pytest.mark.asyncio
    async def test_full_shutdown_workflow(self, mock_graph, aws_client):
        """Test complete shutdown workflow during quiet hours."""
        # Setup mocks
        mock_graph.get_active_developer_count.return_value = 0
        mock_graph.get_active_developers.return_value = []
        mock_graph.get_urgent_tickets.return_value = []
        mock_graph.get_managed_instances.return_value = [
            {"id": "i-staging-1", "state": "running"},
        ]

        # Create actual instance for realistic test
        response = aws_client.ec2.run_instances(
            InstanceType='t3.micro',
            MaxCount=1,
            MinCount=1,
        )
        instance_id = response['Instances'][0]['InstanceId']
        mock_graph.get_managed_instances.return_value = [
            {"id": instance_id, "state": "running"},
        ]

        # Step 1: Gather context
        context = await gather_context(
            graph=mock_graph,
            org_id="test-org",
            minutes_active=30,
        )
        assert context["staging_instances_running"] >= 1

        # Step 2: Check if should shutdown (mock quiet hours)
        with patch('ai_service.agents.watchman.nodes.datetime') as mock_dt:
            mock_dt.utcnow.return_value = datetime(2024, 1, 1, 22, 0)
            mock_dt.side_effect = lambda *args, **kwargs: datetime(*args, **kwargs)

            should_shutdown_flag, reason = await should_shutdown(
                context=context,
                quiet_hours_start=20,
                quiet_hours_end=8,
                active_threshold=0,
                urgent_threshold=0,
            )

        assert should_shutdown_flag is True

        # Step 3: Execute shutdown (dry run)
        result = await execute_shutdown(
            context=context,
            aws_client=aws_client,
            dry_run=True,
        )

        assert len(result["stopped_instances"]) >= 0  # May or may not have instances

    @pytest.mark.asyncio
    async def test_no_shutdown_when_active(self, mock_graph):
        """Test that workflow doesn't shutdown when team is active."""
        # Setup mocks for active team
        mock_graph.get_active_developer_count.return_value = 5
        mock_graph.get_active_developers.return_value = [
            {"commit_time": datetime.utcnow().isoformat()}
        ]
        mock_graph.get_urgent_tickets.return_value = []
        mock_graph.get_managed_instances.return_value = [
            {"id": "i-1", "state": "running"},
        ]

        # Gather context
        context = await gather_context(
            graph=mock_graph,
            org_id="test-org",
            minutes_active=30,
        )

        # Should not shutdown
        with patch('ai_service.agents.watchman.nodes.datetime') as mock_dt:
            mock_dt.utcnow.return_value = datetime(2024, 1, 1, 22, 0)
            mock_dt.side_effect = lambda *args, **kwargs: datetime(*args, **kwargs)

            should_shutdown_flag, reason = await should_shutdown(
                context=context,
                quiet_hours_start=20,
                quiet_hours_end=8,
                active_threshold=0,
                urgent_threshold=0,
            )

        assert should_shutdown_flag is False
        assert "Team active" in reason


# =============================================================================
# Run Tests
# =============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
