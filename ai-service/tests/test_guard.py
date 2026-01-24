"""Guard Agent Tests (Access Guard).

Tests for IAM access revocation with mocked AWS, Slack, and GitHub.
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

from ai_service.agents.guard.nodes import (
    scan_iam_users,
    scan_external_memberships,
    detect_departures,
    detect_stale_users,
    generate_guard_alerts,
    execute_revocation,
    format_guard_report,
    normalize_email,
)
from ai_service.agents.guard.state import GuardState, create_initial_guard_state
from ai_service.integrations.aws import AWSClient, IAMUser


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
def sample_iam_users():
    """Sample IAM user data."""
    return [
        {
            "iam_user_id": "AIDA12345",
            "username": "alice",
            "email": "alice@example.com",
            "access_keys": ["AKIA12345"],
            "groups": ["developers"],
            "last_active": datetime.utcnow().isoformat(),
        },
        {
            "iam_user_id": "AIDA67890",
            "username": "bob",
            "email": "bob@example.com",
            "access_keys": [],
            "groups": ["contractors"],
            "last_active": (datetime.utcnow() - timedelta(days=60)).isoformat(),
        },
        {
            "iam_user_id": "AIDACHARLIE",
            "username": "charlie",
            "email": "charlie+work@example.com",  # Email with +suffix
            "access_keys": ["AKIACHARLIE"],
            "groups": ["team-a"],
            "last_active": datetime.utcnow().isoformat(),
        },
    ]


@pytest.fixture
def sample_slack_emails():
    """Sample Slack workspace member emails."""
    return [
        "alice@example.com",
        "charlie@example.com",  # Without the +work suffix
    ]


@pytest.fixture
def sample_github_emails():
    """Sample GitHub organization member emails."""
    return [
        "alice@example.com",
        "dave@example.com",
    ]


# =============================================================================
# Normalize Email Tests
# =============================================================================

class TestNormalizeEmail:
    """Test email normalization for +suffix handling."""

    def test_normalize_email_basic(self):
        """Test basic email normalization."""
        assert normalize_email("bob@example.com") == "bob@example.com"

    def test_normalize_email_with_plus_suffix(self):
        """Test normalization of email with +suffix (per checklist)."""
        # bob+work@gmail.com should normalize to bob@gmail.com
        assert normalize_email("charlie+work@example.com") == "charlie@example.com"
        assert normalize_email("user+tag@domain.com") == "user@domain.com"

    def test_normalize_email_multiple_plus(self):
        """Test normalization with multiple plus signs."""
        # First + is the tag, everything after first + is removed
        assert normalize_email("user+tag1+tag2@example.com") == "user@example.com"

    def test_normalize_email_no_at_symbol(self):
        """Test handling invalid email."""
        assert normalize_email("notanemail") == "notanemail"

    def test_normalize_email_case_insensitive(self):
        """Test that normalization is case insensitive."""
        assert normalize_email("ALICE@EXAMPLE.COM") == "alice@example.com"


# =============================================================================
# Scan IAM Users Tests
# =============================================================================

class TestScanIAMUsers:
    """Test scan_iam_users node."""

    @pytest.mark.asyncio
    async def test_scan_iam_users_good_case(self, aws_client):
        """Test scanning IAM users (Good Case per checklist)."""
        # Create test users
        aws_client.iam.create_user(UserName='test-user-1')
        aws_client.iam.create_user(UserName='test-user-2')

        users = await scan_iam_users(aws_client)

        assert len(users) >= 2
        assert any(u["username"] == "test-user-1" for u in users)

    @pytest.mark.asyncio
    async def test_scan_iam_users_empty(self, aws_client):
        """Test when no users exist."""
        users = await scan_iam_users(aws_client)
        assert users == []

    @pytest.mark.asyncio
    async def test_scan_iam_users_includes_metadata(self, aws_client):
        """Test user metadata is included."""
        aws_client.iam.create_group(GroupName='test-group')
        aws_client.iam.create_user(UserName='metadata-user')
        aws_client.iam.add_user_to_group(GroupName='test-group', UserName='metadata-user')
        aws_client.iam.create_access_key(UserName='metadata-user')

        users = await scan_iam_users(aws_client)

        user = next((u for u in users if u["username"] == "metadata-user"), None)
        assert user is not None
        assert "groups" in user
        assert "access_keys" in user


# =============================================================================
# Scan External Memberships Tests
# =============================================================================

class TestScanExternalMemberships:
    """Test scan_external_memberships node."""

    @pytest.mark.asyncio
    async def test_scan_external_memberships_with_clients(self):
        """Test scanning with Slack and GitHub clients."""
        mock_slack = AsyncMock()
        mock_slack.get_workspace_members.return_value = ["alice@example.com", "bob@example.com"]

        mock_github = AsyncMock()
        mock_github.get_org_members.return_value = ["alice@example.com"]

        slack_emails, github_emails = await scan_external_memberships(
            slack_client=mock_slack,
            github_client=mock_github,
        )

        assert slack_emails is not None
        assert github_emails is not None

    @pytest.mark.asyncio
    async def test_scan_external_memberships_no_clients(self):
        """Test scanning without clients configured."""
        slack_emails, github_emails = await scan_external_memberships(
            slack_client=None,
            github_client=None,
        )

        assert slack_emails is None
        assert github_emails is None
        # Should not flag users as departed when service unavailable

    @pytest.mark.asyncio
    async def test_scan_external_memberships_slack_only(self):
        """Test scanning with Slack client only."""
        mock_slack = AsyncMock()
        mock_slack.get_workspace_members.return_value = ["alice@example.com"]

        slack_emails, github_emails = await scan_external_memberships(
            slack_client=mock_slack,
            github_client=None,
        )

        assert slack_emails is not None
        assert github_emails is None


# =============================================================================
# Detect Departures Tests
# =============================================================================

class TestDetectDepartures:
    """Test detect_departures node."""

    def test_detect_departures_good_case(self, sample_iam_users, sample_slack_emails, sample_github_emails):
        """Test detecting departed users (Good Case per checklist)."""
        # Bob is in IAM but not in Slack
        # Dave is in GitHub but not in IAM (shouldn't be flagged)
        departed = detect_departures(
            sample_iam_users,
            slack_emails=sample_slack_emails,
            github_emails=sample_github_emails,
        )

        # Bob is missing from Slack
        assert len(departed) >= 1
        bob = next((u for u in departed if u["username"] == "bob"), None)
        assert bob is not None
        assert "slack" in bob["missing_from"]

    def test_detect_departures_no_departures(self):
        """Test when no users are departed."""
        iam_users = [
            {"username": "alice", "email": "alice@example.com", "iam_user_id": "1"},
        ]
        slack_emails = ["alice@example.com"]
        github_emails = ["alice@example.com"]

        departed = detect_departures(iam_users, slack_emails, github_emails)

        assert departed == []

    def test_detect_departures_with_email_normalization(self):
        """Test detection handles +suffix emails correctly (per checklist)."""
        iam_users = [
            {"username": "charlie", "email": "charlie+work@example.com", "iam_user_id": "1"},
        ]
        # Slack has the email without +suffix
        slack_emails = ["charlie@example.com"]

        departed = detect_departures(iam_users, slack_emails, None)

        # Should NOT flag charlie as departed (email normalizes correctly)
        assert departed == []

    def test_detect_departures_slack_service_unavailable(self, sample_iam_users, sample_github_emails):
        """Test that users aren't flagged when Slack is unavailable."""
        departed = detect_departures(
            sample_iam_users,
            slack_emails=None,  # Slack unavailable
            github_emails=sample_github_emails,
        )

        # No one should be flagged because Slack is unavailable
        # This prevents false positives
        assert all("slack" not in u.get("missing_from", []) for u in departed)

    def test_detect_departures_github_service_unavailable(self, sample_iam_users, sample_slack_emails):
        """Test that users aren't flagged when GitHub is unavailable."""
        departed = detect_departures(
            sample_iam_users,
            slack_emails=sample_slack_emails,
            github_emails=None,  # GitHub unavailable
        )

        # Bob should only be flagged for Slack, not GitHub
        bob = next((u for u in departed if u["username"] == "bob"), None)
        if bob:
            assert "github" not in bob.get("missing_from", [])

    def test_detect_departures_case_insensitive(self):
        """Test email comparison is case insensitive."""
        iam_users = [
            {"username": "alice", "email": "ALICE@EXAMPLE.COM", "iam_user_id": "1"},
        ]
        slack_emails = ["alice@example.com"]

        departed = detect_departures(iam_users, slack_emails, None)

        assert departed == []  # Should not be flagged as departed

    def test_detect_departures_missing_email(self):
        """Test handling users without email."""
        iam_users = [
            {"username": "noemail", "email": "", "iam_user_id": "1"},
        ]
        slack_emails = []

        departed = detect_departures(iam_users, slack_emails, None)

        # User without email should not be flagged
        assert departed == []


# =============================================================================
# Detect Stale Users Tests
# =============================================================================

class TestDetectStaleUsers:
    """Test detect_stale_users node."""

    def test_detect_stale_users_good_case(self, sample_iam_users):
        """Test detecting stale users (Good Case per checklist)."""
        # Bob is 60 days old, should be flagged
        stale = detect_stale_users(sample_iam_users, inactive_days=30)

        assert len(stale) >= 1
        bob = next((u for u in stale if u["username"] == "bob"), None)
        assert bob is not None

    def test_detect_stale_users_no_stale(self):
        """Test when no users are stale."""
        users = [
            {"username": "alice", "last_active": datetime.utcnow().isoformat()},
        ]

        stale = detect_stale_users(users, inactive_days=30)

        assert stale == []

    def test_detect_stale_users_never_active(self):
        """Test detecting users who never logged in."""
        users = [
            {"username": "newuser", "last_active": None},
        ]

        stale = detect_stale_users(users, inactive_days=30)

        assert len(stale) == 1
        assert stale[0]["username"] == "newuser"

    def test_detect_stale_users_edge_case_exactly_at_threshold(self):
        """Test user exactly at inactive threshold."""
        users = [
            {"username": "exact", "last_active": (datetime.utcnow() - timedelta(days=30)).isoformat()},
        ]

        stale = detect_stale_users(users, inactive_days=30)

        # At exactly 30 days, should still be considered stale
        assert len(stale) == 1

    def test_detect_stale_users_edge_case_one_day_over(self):
        """Test user one day over threshold."""
        users = [
            {"username": "over", "last_active": (datetime.utcnow() - timedelta(days=31)).isoformat()},
        ]

        stale = detect_stale_users(users, inactive_days=30)

        assert len(stale) == 1


# =============================================================================
# Generate Guard Alerts Tests
# =============================================================================

class TestGenerateGuardAlerts:
    """Test generate_guard_alerts node."""

    def test_generate_alerts_with_departed_users(self):
        """Test alert generation with departed users."""
        departed = [
            {"username": "bob", "email": "bob@example.com", "missing_from": ["slack"]},
        ]
        stale = []

        blocks = generate_guard_alerts(departed, stale, dry_run=True)

        assert "blocks" in blocks
        header_text = blocks["blocks"][0]["text"]["text"]
        assert "DRY RUN" in header_text or "🔍" in header_text

    def test_generate_alerts_action_id(self):
        """Test alert has correct action_id (per checklist)."""
        departed = [
            {"username": "bob", "email": "bob@example.com", "missing_from": ["slack"]},
        ]

        blocks = generate_guard_alerts(departed, [], dry_run=True)

        # Find action elements
        action_block = None
        for block in blocks["blocks"]:
            if block.get("type") == "actions":
                action_block = block
                break

        assert action_block is not None
        assert any(
            elem.get("action_id") == "guard_revoke_departed"
            for elem in action_block["elements"]
        )

    def test_generate_alerts_no_departed_users(self):
        """Test alert when no departed users found."""
        blocks = generate_guard_alerts([], [], dry_run=True)

        # Should show "No departed users" message
        text = str(blocks["blocks"])
        assert "No departed users detected" in text or "✅" in text

    def test_generate_alerts_with_stale_users(self):
        """Test alert includes stale users section."""
        departed = []
        stale = [{"username": "olduser", "last_active": "2023-01-01"}]

        blocks = generate_guard_alerts(departed, stale, dry_run=True)

        text = str(blocks["blocks"])
        assert "Stale Users" in text or "30+" in text

    def test_generate_alerts_live_mode(self):
        """Test alert generation in live mode."""
        blocks = generate_guard_alerts([], [], dry_run=False)

        header_text = blocks["blocks"][0]["text"]["text"]
        assert "LIVE" in header_text or "🔐" in header_text


# =============================================================================
# Execute Revocation Tests
# =============================================================================

class TestExecuteRevocation:
    """Test execute_revocation node."""

    @pytest.mark.asyncio
    async def test_execute_revocation_dry_run(self, aws_client):
        """Test dry run mode doesn't revoke access."""
        users = ["test-user-1", "test-user-2"]

        result = await execute_revocation(
            aws_client,
            users_to_revoke=users,
            dry_run=True,
        )

        assert result["revoked_users"] == users
        assert result["failed_revocations"] == {}

    @pytest.mark.asyncio
    async def test_execute_revocation_live_mode(self, aws_client):
        """Test live revocation mode."""
        # Create user and add to group
        aws_client.iam.create_user(UserName='revoke-test-user')
        aws_client.iam.create_group(GroupName='test-group')
        aws_client.iam.add_user_to_group(GroupName='test-group', UserName='revoke-test-user')

        result = await execute_revocation(
            aws_client,
            users_to_revoke=["revoke-test-user"],
            remove_from_groups=True,
            dry_run=False,
        )

        assert "revoke-test-user" in result["revoked_users"]

    @pytest.mark.asyncio
    async def test_execute_revocation_nonexistent_user(self, aws_client):
        """Test revocation of non-existent user."""
        result = await execute_revocation(
            aws_client,
            users_to_revoke=["nonexistent-user"],
            dry_run=False,
        )

        assert "nonexistent-user" in result["failed_revocations"]

    @pytest.mark.asyncio
    async def test_execute_revocation_partial_failure(self, aws_client):
        """Test handling partial revocation failures."""
        # Create one user, try to revoke two
        aws_client.iam.create_user(UserName='valid-user')

        result = await execute_revocation(
            aws_client,
            users_to_revoke=["valid-user", "nonexistent-user"],
            dry_run=False,
        )

        assert "valid-user" in result["revoked_users"]
        assert "nonexistent-user" in result["failed_revocations"]


# =============================================================================
# Format Report Tests
# =============================================================================

class TestFormatGuardReport:
    """Test format_guard_report node."""

    def test_format_report_dry_run(self):
        """Test report formatting in dry run mode."""
        departed = [{"username": "bob", "email": "bob@example.com", "missing_from": ["slack"]}]
        stale = []
        revoked = {"revoked_users": []}
        failed = {}

        report = format_guard_report(departed, stale, revoked, failed, dry_run=True)

        assert "DRY RUN" in report
        assert "Guard Report" in report
        assert "Departed Users" in report

    def test_format_report_live_mode(self):
        """Test report formatting in live mode."""
        departed = [{"username": "bob", "email": "bob@example.com", "missing_from": ["slack"]}]
        stale = []
        revoked = {"revoked_users": ["bob"]}
        failed = {}

        report = format_guard_report(departed, stale, revoked, failed, dry_run=False)

        assert "LIVE" in report
        assert "bob" in report  # Bob should be in the departed list

    def test_format_report_with_stale(self):
        """Test report with stale users."""
        departed = []
        stale = [{"username": "olduser"}]
        revoked = {}
        failed = {}

        report = format_guard_report(departed, stale, revoked, failed, dry_run=True)

        assert "Stale Users" in report

    def test_format_report_with_failures(self):
        """Test report with failed revocations."""
        departed = []
        stale = []
        revoked = {"revoked_users": []}
        failed = {"bob": "Access denied"}

        report = format_guard_report(departed, stale, revoked, failed, dry_run=True)

        assert "Failed:" in report
        assert "bob" in report


# =============================================================================
# Guard State Tests
# =============================================================================

class TestGuardState:
    """Test Guard state creation."""

    def test_create_initial_state(self):
        """Test initial state creation."""
        state = create_initial_guard_state(
            event_id="evt-123",
            urgency="high",
        )

        assert state["event_id"] == "evt-123"
        assert state["urgency"] == "high"
        assert state["departed_users"] == []
        assert state["stale_users"] == []
        assert state["dry_run"] is True

    def test_state_is_valid_typedict(self):
        """Test state follows TypedDict structure."""
        state = create_initial_guard_state(
            event_id="evt-456",
            urgency="medium",
        )

        # Should have all required keys
        required_keys = [
            "event_id", "urgency", "departed_users", "stale_users",
            "revoked_users", "dry_run", "status", "slack_message",
        ]
        for key in required_keys:
            assert key in state


# =============================================================================
# Integration Tests
# =============================================================================

class TestGuardIntegration:
    """Full Guard workflow integration tests."""

    @pytest.mark.asyncio
    async def test_full_departure_workflow(self, aws_client):
        """Test complete departure detection and revocation workflow."""
        # Setup: Create users (moto IAM doesn't set emails, so we need to test differently)
        aws_client.iam.create_user(UserName='active-user')
        aws_client.iam.create_user(UserName='departed-user')

        # Step 1: Scan IAM - moto creates users without emails by default
        iam_users = await scan_iam_users(aws_client)

        # Users without email are filtered out, so this tests the edge case
        # where we manually add users with emails for testing
        test_iam_users = [
            {"iam_user_id": "1", "username": "active-user", "email": "active@example.com",
             "access_keys": [], "groups": [], "last_active": None},
            {"iam_user_id": "2", "username": "departed-user", "email": "departed@example.com",
             "access_keys": [], "groups": [], "last_active": None},
        ]

        # Step 2: Simulate external memberships
        active_emails = ["active@example.com"]  # departed-user not in this list

        # Step 3: Detect departures
        departed = detect_departures(
            test_iam_users,
            slack_emails=active_emails,
            github_emails=[],
        )

        # departed-user should be flagged
        departed_names = [u["username"] for u in departed]
        assert "departed-user" in departed_names

        # Step 4: Generate alerts
        blocks = generate_guard_alerts(departed, [], dry_run=True)
        assert "blocks" in blocks

        # Step 5: Execute revocation (dry run)
        result = await execute_revocation(
            aws_client,
            users_to_revoke=["departed-user"],
            dry_run=True,
        )

        assert "departed-user" in result["revoked_users"]

    @pytest.mark.asyncio
    async def test_no_false_positives_on_service_unavailable(self, aws_client):
        """Test that service unavailability doesn't cause false departures."""
        # Create user
        aws_client.iam.create_user(UserName='test-user')

        # Scan IAM
        iam_users = await scan_iam_users(aws_client)

        # Detect with Slack unavailable
        departed = detect_departures(
            iam_users,
            slack_emails=None,  # Slack unavailable
            github_emails=None,  # GitHub unavailable
        )

        # Should not flag anyone as departed when services are unavailable
        assert len(departed) == 0


# =============================================================================
# Run Tests
# =============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
