"""Hunter Agent Tests (Zombie Hunter).

Tests for EBS cleanup agent with mocked AWS operations.
Following deployment checklist requirements for rigorous edge-case testing.
"""

import pytest
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch
from datetime import datetime

# Add src to path for imports (dynamic path relative to test file)
_src_dir = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(_src_dir))

from ai_service.agents.hunter.nodes import (
    scan_zombies,
    calculate_waste,
    generate_slack_blocks,
    execute_cleanup,
    format_hunter_report,
)
from ai_service.agents.hunter.state import HunterState, create_initial_hunter_state
from ai_service.integrations.aws import AWSClient, EBSVolume, VolumeState


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture
def aws_client():
    """Create a mocked AWS client for tests."""
    client = AWSClient(mock=True)
    yield client
    client.close()


@pytest.fixture
def sample_zombie_volumes():
    """Sample zombie volume data."""
    return [
        {
            "resource_type": "volume",
            "id": "vol-1234567890abcdef",
            "size_gb": 100,
            "cost_monthly": 8.0,
            "age_days": None,
            "region": "us-east-1",
        },
        {
            "resource_type": "volume",
            "id": "vol-abcdef123456789",
            "size_gb": 500,
            "cost_monthly": 40.0,
            "age_days": None,
            "region": "us-east-1",
        },
    ]


@pytest.fixture
def sample_zombie_snapshots():
    """Sample zombie snapshot data."""
    return [
        {
            "resource_type": "snapshot",
            "id": "snap-1234567890abcdef",
            "size_gb": 200,
            "cost_monthly": 16.0,
            "age_days": 45,
            "region": "us-east-1",
        },
    ]


@pytest.fixture
def sample_waste():
    """Sample waste calculation."""
    return {
        "volume_waste": 48.0,
        "snapshot_waste": 16.0,
        "total_monthly_waste": 64.0,
        "volume_count": 2,
        "snapshot_count": 1,
    }


# =============================================================================
# Scan Zombies Tests
# =============================================================================

class TestScanZombies:
    """Test scan_zombies node."""

    @pytest.mark.asyncio
    async def test_scan_zombies_good_case(self, aws_client):
        """Test finding zombie volumes (Good Case per checklist)."""
        # Create an unattached volume (zombie)
        aws_client.ec2.create_volume(
            Size=100,
            AvailabilityZone='us-east-1a',
            VolumeType='gp2',
        )

        result = await scan_zombies(aws_client)

        assert "zombie_volumes" in result
        assert "zombie_snapshots" in result
        assert "total_monthly_waste" in result
        assert result["scan_timestamp"] is not None
        assert len(result["zombie_volumes"]) >= 1

    @pytest.mark.asyncio
    async def test_scan_zombies_bad_case(self, aws_client):
        """Test when no zombies found (Bad Case per checklist)."""
        # Don't create any volumes
        result = await scan_zombies(aws_client)

        assert result["zombie_volumes"] == []
        assert result["zombie_snapshots"] == []
        assert result["total_monthly_waste"] == 0.0

    @pytest.mark.asyncio
    async def test_scan_zombies_edge_case_timeout(self, aws_client):
        """Test handling API timeout (Edge Case per checklist)."""
        # Mock a timeout scenario by patching the ec2 client
        original_describe_volumes = aws_client.ec2.describe_volumes

        async def timeout_mock(*args, **kwargs):
            raise TimeoutError("API timeout")

        aws_client.ec2.describe_volumes = timeout_mock

        result = await scan_zombies(aws_client)

        # Should handle error gracefully
        assert "error_message" in result
        assert "timeout" in result["error_message"].lower() or result["error_message"] is not None

        # Restore for cleanup
        aws_client.ec2.describe_volumes = original_describe_volumes


# =============================================================================
# Calculate Waste Tests
# =============================================================================

class TestCalculateWaste:
    """Test calculate_waste node."""

    def test_calculate_waste_good_case(self, sample_zombie_volumes, sample_zombie_snapshots):
        """Test waste calculation with resources."""
        waste = calculate_waste(sample_zombie_volumes, sample_zombie_snapshots)

        assert waste["volume_waste"] == 48.0  # 8.0 + 40.0
        assert waste["snapshot_waste"] == 16.0
        assert waste["total_monthly_waste"] == 64.0
        assert waste["volume_count"] == 2
        assert waste["snapshot_count"] == 1

    def test_calculate_waste_empty(self):
        """Test waste calculation with no resources."""
        waste = calculate_waste([], [])

        assert waste["volume_waste"] == 0.0
        assert waste["snapshot_waste"] == 0.0
        assert waste["total_monthly_waste"] == 0.0
        assert waste["volume_count"] == 0
        assert waste["snapshot_count"] == 0

    def test_calculate_waste_volume_only(self, sample_zombie_volumes):
        """Test waste calculation with volumes only."""
        waste = calculate_waste(sample_zombie_volumes, [])

        assert waste["volume_waste"] == 48.0
        assert waste["snapshot_waste"] == 0.0
        assert waste["total_monthly_waste"] == 48.0

    def test_calculate_waste_snapshot_only(self, sample_zombie_snapshots):
        """Test waste calculation with snapshots only."""
        waste = calculate_waste([], sample_zombie_snapshots)

        assert waste["volume_waste"] == 0.0
        assert waste["snapshot_waste"] == 16.0
        assert waste["total_monthly_waste"] == 16.0


# =============================================================================
# Generate Slack Blocks Tests
# =============================================================================

class TestGenerateSlackBlocks:
    """Test generate_slack_blocks node."""

    def test_generate_slack_blocks_dry_run(self, sample_zombie_volumes, sample_zombie_snapshots, sample_waste):
        """Test block generation in dry run mode."""
        blocks = generate_slack_blocks(
            sample_zombie_volumes,
            sample_zombie_snapshots,
            sample_waste,
            dry_run=True,
        )

        assert "blocks" in blocks
        assert len(blocks["blocks"]) > 0
        # Check for DRY RUN mode
        header_text = blocks["blocks"][0]["text"]["text"]
        assert "DRY RUN" in header_text or "🔍" in header_text

    def test_generate_slack_blocks_live_mode(self, sample_zombie_volumes, sample_zombie_snapshots, sample_waste):
        """Test block generation in live mode."""
        blocks = generate_slack_blocks(
            sample_zombie_volumes,
            sample_zombie_snapshots,
            sample_waste,
            dry_run=False,
        )

        assert "blocks" in blocks
        header_text = blocks["blocks"][0]["text"]["text"]
        assert "LIVE" in header_text or "🧟" in header_text

    def test_generate_slack_blocks_action_id(self, sample_zombie_volumes, sample_zombie_snapshots, sample_waste):
        """Test that action button has correct action_id (per checklist)."""
        blocks = generate_slack_blocks(
            sample_zombie_volumes,
            sample_zombie_snapshots,
            sample_waste,
            dry_run=True,
        )

        # Find action elements
        action_block = None
        for block in blocks["blocks"]:
            if block.get("type") == "actions":
                action_block = block
                break

        assert action_block is not None
        assert any(
            elem.get("action_id") == "hunter_delete_zombies"
            for elem in action_block["elements"]
        )

    def test_generate_slack_blocks_cost_formatting(self, sample_zombie_volumes, sample_zombie_snapshots, sample_waste):
        """Test cost formatting in blocks (per checklist: "$50.00/month" format)."""
        blocks = generate_slack_blocks(
            sample_zombie_volumes,
            sample_zombie_snapshots,
            sample_waste,
            dry_run=True,
        )

        # Find the waste text
        waste_text = None
        for block in blocks["blocks"]:
            if block.get("type") == "section":
                text = block.get("text", {}).get("text", "")
                if "Monthly Waste" in text or "$" in text:
                    waste_text = text
                    break

        assert waste_text is not None
        assert "$64.00" in waste_text

    def test_generate_slack_blocks_empty_zombies(self, sample_waste):
        """Test block generation with no zombies."""
        blocks = generate_slack_blocks([], [], sample_waste, dry_run=True)

        assert "blocks" in blocks
        # Should still have header and basic structure
        assert len(blocks["blocks"]) >= 2


# =============================================================================
# Execute Cleanup Tests
# =============================================================================

class TestExecuteCleanup:
    """Test execute_cleanup node."""

    @pytest.mark.asyncio
    async def test_execute_cleanup_dry_run(self, aws_client):
        """Test dry run mode doesn't delete."""
        volumes = ["vol-123", "vol-456"]

        result = await execute_cleanup(
            aws_client,
            volumes_to_delete=volumes,
            snapshots_to_delete=[],
            dry_run=True,
        )

        assert result["deleted_volumes"] == volumes
        assert result["deleted_snapshots"] == []
        assert "monthly_savings" in result

    @pytest.mark.asyncio
    async def test_execute_cleanup_live_mode(self, aws_client):
        """Test live deletion mode."""
        # Create a volume first
        response = aws_client.ec2.create_volume(
            Size=50,
            AvailabilityZone='us-east-1a',
            VolumeType='gp2',
        )
        volume_id = response['VolumeId']

        # Delete it
        result = await execute_cleanup(
            aws_client,
            volumes_to_delete=[volume_id],
            snapshots_to_delete=[],
            dry_run=False,
        )

        assert volume_id in result["deleted_volumes"]

    @pytest.mark.asyncio
    async def test_execute_cleanup_nonexistent_volume(self, aws_client):
        """Test deleting non-existent volume."""
        result = await execute_cleanup(
            aws_client,
            volumes_to_delete=["vol-nonexistent"],
            snapshots_to_delete=[],
            dry_run=False,
        )

        assert "vol-nonexistent" in result["failed_deletions"]
        assert result["deleted_volumes"] == []

    @pytest.mark.asyncio
    async def test_execute_cleanup_partial_failure(self, aws_client):
        """Test handling partial deletion failures."""
        # Create one valid volume
        response = aws_client.ec2.create_volume(
            Size=50,
            AvailabilityZone='us-east-1a',
            VolumeType='gp2',
        )
        valid_id = response['VolumeId']

        result = await execute_cleanup(
            aws_client,
            volumes_to_delete=[valid_id, "vol-nonexistent"],
            snapshots_to_delete=[],
            dry_run=False,
        )

        assert valid_id in result["deleted_volumes"]
        assert "vol-nonexistent" in result["failed_deletions"]


# =============================================================================
# Format Report Tests
# =============================================================================

class TestFormatHunterReport:
    """Test format_hunter_report node."""

    def test_format_report_dry_run(self, sample_waste):
        """Test report formatting in dry run mode."""
        deleted = {"deleted_volumes": [], "deleted_snapshots": []}
        failed = {}

        report = format_hunter_report(sample_waste, deleted, failed, dry_run=True)

        assert "DRY RUN" in report
        assert "Hunter Report" in report
        assert "$64.00" in report  # total waste

    def test_format_report_live_mode(self, sample_waste):
        """Test report formatting in live mode."""
        deleted = {
            "deleted_volumes": ["vol-123"],
            "deleted_snapshots": ["snap-456"],
        }
        failed = {}

        report = format_hunter_report(sample_waste, deleted, failed, dry_run=False)

        assert "LIVE" in report
        assert "vol-123" in report  # Check volume ID is in report

    def test_format_report_with_failures(self, sample_waste):
        """Test report with failed deletions."""
        deleted = {"deleted_volumes": [], "deleted_snapshots": []}
        failed = {"failed_deletions": {"vol-error": "Access denied"}}

        report = format_hunter_report(sample_waste, deleted, failed, dry_run=True)

        assert "Failed Deletions" in report
        assert "vol-error" in report


# =============================================================================
# Hunter State Tests
# =============================================================================

class TestHunterState:
    """Test Hunter state creation."""

    def test_create_initial_state(self):
        """Test initial state creation."""
        state = create_initial_hunter_state(
            event_id="evt-123",
            urgency="high",
        )

        assert state["event_id"] == "evt-123"
        assert state["urgency"] == "high"
        assert state["zombie_volumes"] == []
        assert state["zombie_snapshots"] == []
        assert state["dry_run"] is True

    def test_state_is_valid_typedict(self):
        """Test state follows TypedDict structure."""
        state = create_initial_hunter_state(
            event_id="evt-456",
            urgency="low",
        )

        # Should have all required keys
        required_keys = [
            "event_id", "urgency", "zombie_volumes", "zombie_snapshots",
            "total_monthly_waste", "status", "dry_run",
        ]
        for key in required_keys:
            assert key in state


# =============================================================================
# Integration Tests
# =============================================================================

class TestHunterIntegration:
    """Full Hunter workflow integration tests."""

    @pytest.mark.asyncio
    async def test_full_scan_workflow(self, aws_client):
        """Test complete zombie scan workflow."""
        # Create test resources
        aws_client.ec2.create_volume(
            Size=100,
            AvailabilityZone='us-east-1a',
            VolumeType='gp2',
        )

        # Step 1: Scan
        scan_result = await scan_zombies(aws_client)
        assert len(scan_result["zombie_volumes"]) >= 1

        # Step 2: Calculate waste
        waste = calculate_waste(
            scan_result["zombie_volumes"],
            scan_result["zombie_snapshots"],
        )
        assert waste["total_monthly_waste"] >= 0

        # Step 3: Generate blocks
        blocks = generate_slack_blocks(
            scan_result["zombie_volumes"],
            scan_result["zombie_snapshots"],
            waste,
            dry_run=True,
        )
        assert "blocks" in blocks

    @pytest.mark.asyncio
    async def test_idempotency_check(self, aws_client):
        """Test that running scan twice doesn't double count (per checklist)."""
        # Create one zombie volume
        aws_client.ec2.create_volume(
            Size=100,
            AvailabilityZone='us-east-1a',
            VolumeType='gp2',
        )

        # Scan twice
        result1 = await scan_zombies(aws_client)
        result2 = await scan_zombies(aws_client)

        # Should have same count (idempotent)
        assert len(result1["zombie_volumes"]) == len(result2["zombie_volumes"])


# =============================================================================
# Run Tests
# =============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
