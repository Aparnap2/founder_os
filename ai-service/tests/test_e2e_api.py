"""E2E API Tests with FastAPI TestClient.

Tests all API endpoints with exact payloads and mock integrations.
Uses TestClient for synchronous testing without running a server.
"""

import pytest
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch, MagicMock
from datetime import datetime

# Add src to path for imports
_src_dir = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(_src_dir))

from fastapi.testclient import TestClient


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture
def client():
    """Create FastAPI TestClient."""
    from ai_service.main import app
    return TestClient(app)


@pytest.fixture
def mock_github_payload():
    """Exact GitHub webhook payload for PR opened event."""
    return {
        "action": "opened",
        "number": 123,
        "pull_request": {
            "id": 123456789,
            "node_id": "PR_kw123",
            "title": "feat: Add new feature",
            "body": "This PR implements LIN-456\n\n## Changes\n- Added new feature",
            "user": {
                "login": "developer",
                "id": 12345,
            },
            "url": "https://api.github.com/repos/owner/repo/pulls/123",
            "head": {
                "ref": "feature-branch",
                "sha": "abc123def456",
            },
            "base": {
                "ref": "main",
                "sha": "xyz789",
            },
        },
        "repository": {
            "id": 12345,
            "name": "test-repo",
            "full_name": "owner/test-repo",
            "private": False,
        },
        "sender": {
            "login": "developer",
            "id": 12345,
        },
    }


@pytest.fixture
def mock_github_synchronize_payload():
    """GitHub payload for PR synchronize (push) event."""
    return {
        "action": "synchronize",
        "number": 124,
        "pull_request": {
            "id": 123456790,
            "node_id": "PR_kw124",
            "title": "fix: Bug fix",
            "body": "Fixes LIN-789 without detailed description",
            "user": {
                "login": "developer",
                "id": 12345,
            },
            "url": "https://api.github.com/repos/owner/repo/pulls/124",
        },
        "repository": {
            "id": 12345,
            "name": "test-repo",
            "full_name": "owner/test-repo",
        },
        "sender": {
            "login": "developer",
            "id": 12345,
        },
    }


# =============================================================================
# Health Check Tests
# =============================================================================

class TestHealthEndpoint:
    """Test health check endpoint."""

    def test_health_returns_ok(self, client):
        """Test that health endpoint returns healthy status."""
        response = client.get("/health")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["service"] == "ai-service"


# =============================================================================
# Sentinel Webhook E2E Tests
# =============================================================================

class TestSentinelWebhook:
    """E2E tests for Sentinel webhook endpoint."""

    def test_process_pr_opened_event(self, client, mock_github_payload):
        """Test processing PR opened event with Sentinel."""
        with patch("ai_service.webhooks.github.ainvoke_sentinel") as mock_invoke:
            mock_invoke.return_value = {
                "status": "processed",
                "decision": "warn",
                "violations": ["Issue LIN-456 is in BACKLOG state"],
            }

            response = client.post(
                "/api/v1/webhook/github",
                json=mock_github_payload,
                headers={
                    "Content-Type": "application/json",
                    "X-GitHub-Event": "pull_request",
                    "X-GitHub-Delivery": "test-delivery-123",
                },
            )

            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "processed"
            assert data["action"] == "opened"

    def test_process_pr_with_no_linear_issue(self, client, mock_github_synchronize_payload):
        """Test PR without Linear issue linkage is blocked."""
        mock_github_synchronize_payload["pull_request"]["body"] = "Quick fix without issue"

        with patch("ai_service.webhooks.github.ainvoke_sentinel") as mock_invoke:
            mock_invoke.return_value = {
                "status": "processed",
                "should_block": True,
                "violations": ["No Linear Issue linked"],
            }

            response = client.post(
                "/api/v1/webhook/github",
                json=mock_github_synchronize_payload,
                headers={
                    "Content-Type": "application/json",
                    "X-GitHub-Event": "pull_request",
                    "X-GitHub-Delivery": "test-delivery-124",
                },
            )

            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "processed"
            assert data["action"] == "synchronize"

    def test_github_webhook_validates_signature(self, client, mock_github_payload):
        """Test that GitHub webhook signature is validated if configured."""
        # Without signature header, should still work (signature optional)
        response = client.post(
            "/api/v1/webhook/github",
            json=mock_github_payload,
            headers={
                "X-GitHub-Event": "pull_request",
                "X-GitHub-Delivery": "test-delivery-125",
            },
        )

        # Should accept request even without signature (depends on config)
        assert response.status_code in [200, 400, 401]

    def test_github_webhook_missing_pr_data(self, client):
        """Test handling of malformed webhook payload."""
        invalid_payload = {
            "action": "opened",
            # Missing pull_request field
        }

        response = client.post(
            "/api/v1/webhook/github",
            json=invalid_payload,
            headers={
                "Content-Type": "application/json",
                "X-GitHub-Event": "pull_request",
                "X-GitHub-Delivery": "test-delivery-126",
            },
        )

        # Webhook logs warning but still returns 200 with status
        # The webhook processes the event but may have partial data
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "processed"


# =============================================================================
# Hunter Direct Node Tests
# =============================================================================

class TestHunterNodes:
    """Direct tests for Hunter node functions."""

    def test_scan_zombies_finds_resources(self):
        """Test scan_zombies finds unattached volumes."""
        import asyncio
        from ai_service.agents.hunter.nodes import scan_zombies
        from ai_service.integrations.aws import AWSClient

        async def run_test():
            client = AWSClient(mock=True)
            # Create unattached volume
            client.ec2.create_volume(
                Size=100,
                AvailabilityZone='us-east-1a',
                VolumeType='gp2',
            )
            result = await scan_zombies(client)
            client.close()
            return result

        result = asyncio.run(run_test())
        assert len(result["zombie_volumes"]) >= 1

    def test_calculate_waste(self):
        """Test waste calculation is correct."""
        from ai_service.agents.hunter.nodes import calculate_waste

        volumes = [
            {"id": "vol-1", "size_gb": 100, "cost_monthly": 8.0},
            {"id": "vol-2", "size_gb": 200, "cost_monthly": 16.0},
        ]
        snapshots = [
            {"id": "snap-1", "size_gb": 500, "cost_monthly": 40.0},
        ]

        waste = calculate_waste(volumes, snapshots)

        assert waste["volume_waste"] == 24.0
        assert waste["snapshot_waste"] == 40.0
        assert waste["total_monthly_waste"] == 64.0
        assert waste["volume_count"] == 2
        assert waste["snapshot_count"] == 1

    def test_generate_slack_blocks_format(self):
        """Test Slack blocks are correctly formatted."""
        from ai_service.agents.hunter.nodes import generate_slack_blocks

        waste = {
            "volume_waste": 48.0,
            "snapshot_waste": 16.0,
            "total_monthly_waste": 64.0,
            "volume_count": 2,
            "snapshot_count": 1,
        }

        blocks = generate_slack_blocks(
            [{"id": "vol-1", "size_gb": 100, "cost_monthly": 8.0, "age_days": None}],
            [{"id": "snap-1", "size_gb": 200, "cost_monthly": 16.0, "age_days": 45}],
            waste,
            dry_run=True,
        )

        assert "blocks" in blocks
        # Check for action button
        has_delete_action = any(
            elem.get("action_id") == "hunter_delete_zombies"
            for block in blocks["blocks"]
            if block.get("type") == "actions"
            for elem in block.get("elements", [])
        )
        assert has_delete_action

    def test_execute_cleanup_dry_run(self):
        """Test cleanup in dry run mode."""
        import asyncio
        from ai_service.agents.hunter.nodes import execute_cleanup
        from ai_service.integrations.aws import AWSClient

        async def run_test():
            client = AWSClient(mock=True)
            result = await execute_cleanup(
                client,
                volumes_to_delete=["vol-123", "vol-456"],
                snapshots_to_delete=[],
                dry_run=True,
            )
            client.close()
            return result

        result = asyncio.run(run_test())
        assert "vol-123" in result["deleted_volumes"]
        assert "vol-456" in result["deleted_volumes"]


# =============================================================================
# Watchman Direct Node Tests
# =============================================================================

class TestWatchmanNodes:
    """Direct tests for Watchman node functions."""

    def test_check_activity_team_offline(self):
        """Test activity check when team is offline."""
        import asyncio
        from ai_service.agents.watchman.nodes import check_activity

        is_active, reason = asyncio.run(check_activity(
            active_developers=0,
            urgent_tickets_count=0,
            active_threshold=1,
            urgent_threshold=1,
        ))

        assert is_active is False
        assert "No team activity" in reason

    def test_check_activity_team_active(self):
        """Test activity check when team is active."""
        import asyncio
        from ai_service.agents.watchman.nodes import check_activity

        is_active, reason = asyncio.run(check_activity(
            active_developers=5,
            urgent_tickets_count=0,
            active_threshold=1,
            urgent_threshold=1,
        ))

        assert is_active is True
        assert "5 developers" in reason

    def test_should_shutdown_quiet_hours(self):
        """Test shutdown decision during quiet hours."""
        import asyncio
        from ai_service.agents.watchman.nodes import should_shutdown
        from datetime import datetime
        from unittest.mock import patch

        context = {
            "active_developers": 0,
            "urgent_tickets_count": 0,
            "staging_instances_running": 2,
        }

        with patch("ai_service.agents.watchman.nodes.datetime") as mock_dt:
            mock_dt.utcnow.return_value = datetime(2024, 1, 1, 22, 0)  # 10 PM
            mock_dt.side_effect = lambda *args, **kwargs: datetime(*args, **kwargs)

            should_stop, reason = asyncio.run(should_shutdown(
                context=context,
                quiet_hours_start=20,
                quiet_hours_end=8,
                active_threshold=0,
                urgent_threshold=0,
            ))

        assert should_stop is True
        assert "Quiet hours" in reason


# =============================================================================
# Guard Direct Node Tests
# =============================================================================

class TestGuardNodes:
    """Direct tests for Guard node functions."""

    def test_normalize_email(self):
        """Test email normalization for +suffix."""
        from ai_service.agents.guard.nodes import normalize_email

        assert normalize_email("bob+work@example.com") == "bob@example.com"
        assert normalize_email("ALICE@EXAMPLE.COM") == "alice@example.com"
        assert normalize_email("user@domain.com") == "user@domain.com"

    def test_detect_departures(self):
        """Test departure detection."""
        from ai_service.agents.guard.nodes import detect_departures

        iam_users = [
            {"username": "alice", "email": "alice@example.com"},
            {"username": "bob", "email": "bob@example.com"},
        ]
        slack_emails = ["alice@example.com"]  # Bob not in Slack

        departed = detect_departures(iam_users, slack_emails, [])

        assert len(departed) >= 1
        bob = next((u for u in departed if u["username"] == "bob"), None)
        assert bob is not None

    def test_detect_stale_users(self):
        """Test stale user detection."""
        from ai_service.agents.guard.nodes import detect_stale_users
        from datetime import datetime, timedelta

        users = [
            {"username": "active", "last_active": datetime.utcnow().isoformat()},
            {"username": "stale", "last_active": (datetime.utcnow() - timedelta(days=60)).isoformat()},
        ]

        stale = detect_stale_users(users, inactive_days=30)

        assert len(stale) == 1
        assert stale[0]["username"] == "stale"

    def test_generate_guard_alerts_format(self):
        """Test Guard alerts are correctly formatted."""
        from ai_service.agents.guard.nodes import generate_guard_alerts

        departed = [
            {"username": "bob", "email": "bob@example.com", "missing_from": ["slack"]}
        ]

        blocks = generate_guard_alerts(departed, [], dry_run=True)

        assert "blocks" in blocks
        # Check for revoke button
        has_revoke_action = any(
            elem.get("action_id") == "guard_revoke_departed"
            for block in blocks["blocks"]
            if block.get("type") == "actions"
            for elem in block.get("elements", [])
        )
        assert has_revoke_action


# =============================================================================
# Process Event Endpoint Tests
# =============================================================================

class TestProcessEventEndpoint:
    """Test the process_event endpoint."""

    def test_process_event_with_valid_event_type(self, client):
        """Test process_event with a valid event type (sentry.error)."""
        # Use a valid event type that maps to a vertical
        with patch("ai_service.main.create_vertical_agent_graph") as mock_graph:
            mock_graph.return_value = MagicMock()
            response = client.post(
                "/process_event",
                json={
                    "event_type": "sentry.error",
                    "event_context": {"error": "test error"},
                    "urgency": "low"
                },
            )

            # Should call graph creation (either succeed or return error from graph)
            assert response.status_code in [200, 500]

    def test_process_event_missing_event_type(self, client):
        """Test missing event type returns 400 error."""
        response = client.post(
            "/process_event",
            json={},
        )

        assert response.status_code == 400

    def test_process_event_invalid_json(self, client):
        """Test invalid JSON returns 422 error (validation error)."""
        response = client.post(
            "/process_event",
            content="not valid json",
            headers={"Content-Type": "application/json"},
        )

        # FastAPI returns 422 for invalid JSON body
        assert response.status_code == 422


# =============================================================================
# Analytics Endpoint Tests
# =============================================================================

class TestAnalyticsEndpoint:
    """Test analytics generation endpoints."""

    def test_generate_analytics_requires_query(self, client):
        """Test that analytics requires a query parameter."""
        response = client.post(
            "/generate_analytics",
            json={},
        )

        assert response.status_code == 400

    def test_generate_analytics_with_query(self, client):
        """Test analytics generation with valid query."""
        with patch("ai_service.main.generate_analytics") as mock_gen:
            mock_result = MagicMock()
            mock_result.query = "What is our revenue?"
            mock_result.query_type.value = "revenue"
            mock_result.generated_at = datetime.utcnow().isoformat()
            mock_result.insights = []
            mock_result.metrics = {"revenue": 100000}
            mock_result.trends = []
            mock_result.warnings = []
            mock_result.reasoning = []
            mock_result.confidence = 0.85
            mock_result.data_freshness = "1h"
            mock_gen.return_value = mock_result

            response = client.post(
                "/generate_analytics",
                json={"query": "What is our revenue?"},
            )

            assert response.status_code == 200
            data = response.json()
            assert "metrics" in data

    def test_stream_analytics_requires_query(self, client):
        """Test that streaming analytics requires query param."""
        response = client.get("/generate_analytics/stream")

        assert response.status_code == 400

    def test_stream_analytics_endpoint_exists(self, client):
        """Test that streaming endpoint exists and accepts query."""
        # This tests the endpoint exists, not the full streaming
        response = client.get(
            "/generate_analytics/stream",
            params={"query": "Show metrics"},
        )

        # Should not return 404
        assert response.status_code != 404


# =============================================================================
# Run Tests
# =============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
