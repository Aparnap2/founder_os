"""Test LLM Evaluation Framework - Comprehensive unit tests.

This test suite provides 100% coverage for evaluation/metrics.py
"""

import sys
sys.path.insert(0, 'src')

import pytest
import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from typing import Dict, Any, List


class TestDecisionRecordSerialization:
    """Test DecisionRecord serialization/deserialization."""

    def test_to_dict(self):
        """Test serializing decision record to dict."""
        from ai_service.evaluation.metrics import DecisionRecord

        record = DecisionRecord(
            decision_id="dec-123",
            agent="sentinel",
            event_type="pr.opened",
            action="approve",
            confidence=0.85,
            reasoning="Has Linear issue linked",
            context={"pr_number": 123, "risk_score": 0.3},
        )

        data = record.to_dict()

        assert data["decision_id"] == "dec-123"
        assert data["agent"] == "sentinel"
        assert data["event_type"] == "pr.opened"
        assert data["action"] == "approve"
        assert data["confidence"] == 0.85
        assert data["reasoning"] == "Has Linear issue linked"
        assert data["context"]["pr_number"] == 123
        assert data["feedback"] is None
        assert data["feedback_reasoning"] is None
        assert data["feedback_timestamp"] is None
        assert "timestamp" in data

    def test_from_dict(self):
        """Test deserializing decision record from dict."""
        from ai_service.evaluation.metrics import DecisionRecord

        data = {
            "decision_id": "dec-456",
            "agent": "hunter",
            "event_type": "zombie_detected",
            "action": "scan",
            "confidence": 0.92,
            "reasoning": "Unattached volume found",
            "context": {"volume_id": "vol-123"},
            "timestamp": "2024-01-15T10:30:00",
            "feedback": "approved",
            "feedback_reasoning": "Correct action",
            "feedback_timestamp": "2024-01-15T11:00:00",
        }

        record = DecisionRecord.from_dict(data)

        assert record.decision_id == "dec-456"
        assert record.agent == "hunter"
        assert record.action == "scan"
        assert record.feedback == "approved"
        assert record.feedback_reasoning == "Correct action"

    def test_roundtrip_serialization(self):
        """Test to_dict -> from_dict roundtrip preserves data."""
        from ai_service.evaluation.metrics import DecisionRecord

        original = DecisionRecord(
            decision_id="dec-789",
            agent="guard",
            event_type="user_departed",
            action="alert",
            confidence=0.78,
            reasoning="User not in Slack",
            context={"username": "john@example.com"},
        )
        original.record_feedback("approved", "Good detection")

        # Serialize and deserialize
        data = original.to_dict()
        restored = DecisionRecord.from_dict(data)

        assert restored.decision_id == original.decision_id
        assert restored.agent == original.agent
        assert restored.action == original.action
        assert restored.confidence == original.confidence
        assert restored.feedback == original.feedback


class TestEvaluationMetrics:
    """Test EvaluationMetrics dataclass."""

    def test_accuracy_with_no_decisions(self):
        """Test accuracy calculation with no decisions."""
        from ai_service.evaluation.metrics import EvaluationMetrics

        metrics = EvaluationMetrics(agent="sentinel")

        assert metrics.accuracy == 0.0

    def test_accuracy_with_pending_feedback(self):
        """Test accuracy ignores pending feedback."""
        from ai_service.evaluation.metrics import EvaluationMetrics

        metrics = EvaluationMetrics(
            agent="sentinel",
            total_decisions=10,
            correct_decisions=5,
            pending_feedback=5,
        )

        # Only 5 decisions have feedback, 5 correct
        assert metrics.accuracy == 1.0  # 5/5

    def test_accuracy_all_correct(self):
        """Test accuracy when all decisions are correct."""
        from ai_service.evaluation.metrics import EvaluationMetrics

        metrics = EvaluationMetrics(
            agent="sentinel",
            total_decisions=100,
            correct_decisions=90,
            pending_feedback=10,
        )

        # accuracy = correct / (total - pending) = 90 / (100 - 10) = 1.0
        assert metrics.accuracy == 1.0

    def test_accuracy_some_wrong(self):
        """Test accuracy with some wrong decisions."""
        from ai_service.evaluation.metrics import EvaluationMetrics

        metrics = EvaluationMetrics(
            agent="sentinel",
            total_decisions=100,
            correct_decisions=72,
            pending_feedback=8,  # 8 pending, 92 with feedback
        )

        # 72 correct out of 92 with feedback = 78.26%
        assert abs(metrics.accuracy - 0.7826) < 0.01

    def test_to_dict(self):
        """Test EvaluationMetrics serialization."""
        from ai_service.evaluation.metrics import EvaluationMetrics

        metrics = EvaluationMetrics(
            agent="sentinel",
            total_decisions=50,
            correct_decisions=45,
            pending_feedback=5,
            average_confidence=0.85,
        )

        data = metrics.to_dict()

        assert data["agent"] == "sentinel"
        assert data["total_decisions"] == 50
        assert data["correct_decisions"] == 45
        assert data["pending_feedback"] == 5
        # accuracy = 45 / (50 - 5) = 1.0
        assert data["accuracy"] == 1.0
        assert data["average_confidence"] == 0.85


class TestDecisionStoreRedis:
    """Test DecisionStore with Redis backend."""

    @pytest.fixture
    def mock_store(self):
        """Create a DecisionStore with mocked Redis."""
        from ai_service.evaluation.metrics import DecisionStore

        store = DecisionStore()
        store._client = AsyncMock()
        return store

    @pytest.mark.asyncio
    async def test_get_decision_found(self, mock_store):
        """Test getting an existing decision."""
        from ai_service.evaluation.metrics import DecisionStore
        import json

        # Setup mock to return a decision
        decision_data = {
            "decision_id": "dec-123",
            "agent": "sentinel",
            "event_type": "pr.opened",
            "action": "approve",
            "confidence": 0.85,
            "reasoning": "Test",
            "context": {},
            "timestamp": datetime.now().isoformat(),
            "feedback": None,
            "feedback_reasoning": None,
            "feedback_timestamp": None,
        }
        mock_store._client.get = AsyncMock(return_value=json.dumps(decision_data))

        result = await mock_store.get_decision("sentinel", "dec-123")

        assert result is not None
        assert result.decision_id == "dec-123"
        assert result.action == "approve"

    @pytest.mark.asyncio
    async def test_get_decision_not_found(self, mock_store):
        """Test getting a non-existent decision."""
        mock_store._client.get = AsyncMock(return_value=None)

        result = await mock_store.get_decision("sentinel", "non-existent")

        assert result is None

    @pytest.mark.asyncio
    async def test_get_decision_error(self, mock_store):
        """Test getting decision with Redis error."""
        mock_store._client.get = AsyncMock(side_effect=Exception("Redis error"))

        result = await mock_store.get_decision("sentinel", "dec-123")

        assert result is None

    @pytest.mark.asyncio
    async def test_record_feedback_found(self, mock_store):
        """Test recording feedback on existing decision."""
        import json
        from ai_service.evaluation.metrics import DecisionRecord

        # Setup existing decision
        decision_data = {
            "decision_id": "dec-123",
            "agent": "sentinel",
            "event_type": "pr.opened",
            "action": "approve",
            "confidence": 0.85,
            "reasoning": "Test",
            "context": {},
            "timestamp": datetime.now().isoformat(),
            "feedback": None,
            "feedback_reasoning": None,
            "feedback_timestamp": None,
        }
        mock_store._client.get = AsyncMock(return_value=json.dumps(decision_data))
        mock_store._client.set = AsyncMock(return_value=True)

        result = await mock_store.record_feedback("dec-123", "sentinel", "approved", "Correct")

        assert result is True
        # Verify set was called with updated feedback
        mock_store._client.set.assert_called_once()

    @pytest.mark.asyncio
    async def test_record_feedback_not_found(self, mock_store):
        """Test recording feedback on non-existent decision."""
        mock_store._client.get = AsyncMock(return_value=None)

        result = await mock_store.record_feedback("non-existent", "sentinel", "approved")

        assert result is False

    @pytest.mark.asyncio
    async def test_get_decision_count_agent(self, mock_store):
        """Test getting decision count for specific agent."""
        mock_store._client.keys = AsyncMock(return_value=["key1", "key2", "key3"])

        count = await mock_store.get_decision_count("sentinel")

        assert count == 3
        mock_store._client.keys.assert_called_once()

    @pytest.mark.asyncio
    async def test_get_decision_count_all(self, mock_store):
        """Test getting total decision count for all agents."""
        mock_store._client.keys = AsyncMock(return_value=["key1", "key2"])

        count = await mock_store.get_decision_count()

        assert count == 2

    @pytest.mark.asyncio
    async def test_get_decision_count_error(self, mock_store):
        """Test getting decision count with error."""
        mock_store._client.keys = AsyncMock(side_effect=Exception("Redis error"))

        count = await mock_store.get_decision_count()

        assert count == 0

    @pytest.mark.asyncio
    async def test_get_accuracy_with_decisions(self, mock_store):
        """Test accuracy calculation with decisions."""
        import json
        from ai_service.evaluation.metrics import DecisionRecord

        # Create mock decisions with feedback - use naive datetime
        now = datetime.now()
        decision_data = {
            "decision_id": "dec-1",
            "agent": "sentinel",
            "event_type": "pr.opened",
            "action": "approve",
            "confidence": 0.85,
            "reasoning": "Test",
            "context": {},
            "timestamp": now.isoformat(),
            "feedback": "approved",
            "feedback_reasoning": None,
            "feedback_timestamp": now.isoformat(),
        }
        mock_store._client.keys = AsyncMock(return_value=["key1"])
        mock_store._client.get = AsyncMock(return_value=json.dumps(decision_data))

        accuracy = await mock_store.get_accuracy("sentinel", days=30)

        assert accuracy == 1.0  # 1 correct / 1 total

    @pytest.mark.asyncio
    async def test_get_accuracy_no_decisions(self, mock_store):
        """Test accuracy calculation with no decisions."""
        mock_store._client.keys = AsyncMock(return_value=[])

        accuracy = await mock_store.get_accuracy("sentinel", days=30)

        assert accuracy == 0.0


class TestAccuracyCalculator:
    """Test AccuracyCalculator class."""

    def test_is_correct_approve_variants(self):
        """Test is_correct for approve action with various feedback."""
        from ai_service.evaluation.metrics import AccuracyCalculator

        assert AccuracyCalculator.is_correct("approve", "approved") is True
        assert AccuracyCalculator.is_correct("approve", "approve") is True
        assert AccuracyCalculator.is_correct("approve", "correct") is True
        assert AccuracyCalculator.is_correct("approve", "yes") is True

    def test_is_correct_block_variants(self):
        """Test is_correct for block action with various feedback."""
        from ai_service.evaluation.metrics import AccuracyCalculator

        assert AccuracyCalculator.is_correct("block", "rejected") is True
        assert AccuracyCalculator.is_correct("block", "reject") is True
        assert AccuracyCalculator.is_correct("block", "block") is True
        assert AccuracyCalculator.is_correct("block", "incorrect") is True
        assert AccuracyCalculator.is_correct("block", "no") is True

    def test_is_correct_wrong_decisions(self):
        """Test is_correct for wrong decisions."""
        from ai_service.evaluation.metrics import AccuracyCalculator

        assert AccuracyCalculator.is_correct("approve", "rejected") is False
        assert AccuracyCalculator.is_correct("approve", "incorrect") is False
        assert AccuracyCalculator.is_correct("approve", "no") is False
        assert AccuracyCalculator.is_correct("block", "approved") is False
        assert AccuracyCalculator.is_correct("block", "correct") is False

    def test_is_correct_normalization(self):
        """Test is_correct normalizes input."""
        from ai_service.evaluation.metrics import AccuracyCalculator

        # Trim whitespace
        assert AccuracyCalculator.is_correct("  approve  ", "  approved  ") is True
        # Case insensitive
        assert AccuracyCalculator.is_correct("APPROVE", "Approved") is True

    def test_is_correct_other_actions(self):
        """Test is_correct for non-approve/block actions."""
        from ai_service.evaluation.metrics import AccuracyCalculator

        # Same action = correct
        assert AccuracyCalculator.is_correct("warn", "warn") is True
        assert AccuracyCalculator.is_correct("scan", "scan") is True
        # Different action = incorrect
        assert AccuracyCalculator.is_correct("warn", "scan") is False

    def test_calculate_from_records_partial_feedback(self):
        """Test calculate_from_records with partial feedback."""
        from ai_service.evaluation.metrics import AccuracyCalculator, DecisionRecord

        records = [
            DecisionRecord(
                decision_id="1", agent="sentinel", event_type="pr",
                action="approve", confidence=0.9, reasoning="test",
            ),
            DecisionRecord(
                decision_id="2", agent="sentinel", event_type="pr",
                action="block", confidence=0.8, reasoning="test",
            ),
            DecisionRecord(
                decision_id="3", agent="sentinel", event_type="pr",
                action="approve", confidence=0.7, reasoning="test",
            ),
        ]
        # Only 2 have feedback, both correct
        records[0].record_feedback("approved")
        records[1].record_feedback("rejected")

        result = AccuracyCalculator.calculate_from_records(records)

        assert result["accuracy"] == 1.0  # 2/2
        assert result["correct"] == 2
        assert result["total"] == 3
        assert result["with_feedback"] == 2
        assert abs(result["average_confidence"] - 0.8) < 0.01

    def test_calculate_from_records_mixed_results(self):
        """Test calculate_from_records with mixed correct/wrong."""
        from ai_service.evaluation.metrics import AccuracyCalculator, DecisionRecord

        records = [
            DecisionRecord(
                decision_id="1", agent="sentinel", event_type="pr",
                action="approve", confidence=0.9, reasoning="test",
            ),
            DecisionRecord(
                decision_id="2", agent="sentinel", event_type="pr",
                action="block", confidence=0.8, reasoning="test",
            ),
        ]
        # 1 correct, 1 wrong
        records[0].record_feedback("approved")  # Correct
        records[1].record_feedback("approved")  # Wrong (agent blocked, human approved)

        result = AccuracyCalculator.calculate_from_records(records)

        assert result["accuracy"] == 0.5  # 1/2
        assert result["correct"] == 1


class TestMetricsCollector:
    """Test MetricsCollector class."""

    def test_get_event_type_counts_empty(self):
        """Test get_event_type_counts with empty collector."""
        from ai_service.evaluation.metrics import MetricsCollector

        collector = MetricsCollector()
        counts = collector.get_event_type_counts()

        assert counts == {}

    def test_get_event_type_counts_returns_copy(self):
        """Test that get_event_type_counts returns a copy."""
        from ai_service.evaluation.metrics import MetricsCollector

        collector = MetricsCollector()
        collector.record_event_type("test")
        counts1 = collector.get_event_type_counts()
        counts1["test"] = 100
        counts2 = collector.get_event_type_counts()

        assert counts2["test"] == 1  # Original unchanged

    def test_get_confidence_trend(self):
        """Test confidence trend calculation."""
        from ai_service.evaluation.metrics import MetricsCollector

        collector = MetricsCollector()
        for i in range(15):
            collector.record_decision(0.5 + (i * 0.03))  # Increasing confidence

        trend = collector.get_confidence_trend(window=10)

        assert len(trend) == 10
        assert trend[0] < trend[-1]  # Increasing trend

    def test_get_confidence_trend_short(self):
        """Test confidence trend with fewer than window decisions."""
        from ai_service.evaluation.metrics import MetricsCollector

        collector = MetricsCollector()
        collector.record_decision(0.8)
        collector.record_decision(0.9)

        trend = collector.get_confidence_trend(window=10)

        assert len(trend) == 2

    def test_get_confidence_trend_empty(self):
        """Test confidence trend with empty collector."""
        from ai_service.evaluation.metrics import MetricsCollector

        collector = MetricsCollector()
        trend = collector.get_confidence_trend()

        assert trend == []


class TestEvaluationReporter:
    """Test EvaluationReporter class."""

    @pytest.fixture
    def mock_reporter(self):
        """Create reporter with mocked store."""
        from ai_service.evaluation.metrics import EvaluationReporter

        reporter = EvaluationReporter()
        reporter._store = AsyncMock()
        return reporter

    @pytest.mark.asyncio
    async def test_generate_report_all_agents(self, mock_reporter):
        """Test generating report for all agents."""
        mock_reporter._store.get_accuracy = AsyncMock(return_value=0.75)
        mock_reporter._store.get_decision_count = AsyncMock(return_value=200)

        report = await mock_reporter.generate_report(agent=None)

        assert report["agent"] == "all"
        assert "generated_at" in report
        assert report["metrics"]["accuracy"] == 0.75
        assert report["metrics"]["total_decisions"] == 200

    @pytest.mark.asyncio
    async def test_generate_report_error(self, mock_reporter):
        """Test generating report with error."""
        mock_reporter._store.get_accuracy = AsyncMock(side_effect=Exception("DB error"))

        report = await mock_reporter.generate_report(agent="sentinel")

        assert "error" in report
        assert report["agent"] == "sentinel"

    @pytest.mark.asyncio
    async def test_generate_trend_report(self, mock_reporter):
        """Test generating trend report."""
        mock_reporter._store.get_accuracy = AsyncMock(return_value=0.8)

        report = await mock_reporter.generate_trend_report("sentinel", periods=7)

        assert report["agent"] == "sentinel"
        assert report["periods"] == 7
        assert len(report["trends"]) == 7
        assert "generated_at" in report

        # Check trend structure
        for trend in report["trends"]:
            assert "days_ago" in trend
            assert "accuracy" in trend


class TestConvenienceFunctions:
    """Test convenience functions."""

    @pytest.mark.asyncio
    async def test_record_decision_function(self):
        """Test record_decision convenience function."""
        from ai_service.evaluation.metrics import record_decision

        with patch('ai_service.evaluation.metrics.DecisionStore') as MockStore:
            mock_instance = AsyncMock()
            mock_instance.record_decision = AsyncMock(return_value=True)
            MockStore.return_value = mock_instance

            result = await record_decision(
                decision_id="dec-123",
                agent="sentinel",
                event_type="pr.opened",
                action="approve",
                confidence=0.85,
                reasoning="Test",
            )

            assert result is True
            mock_instance.record_decision.assert_called_once()

    @pytest.mark.asyncio
    async def test_record_feedback_function(self):
        """Test record_feedback convenience function."""
        from ai_service.evaluation.metrics import record_feedback

        with patch('ai_service.evaluation.metrics.DecisionStore') as MockStore:
            mock_instance = AsyncMock()
            mock_instance.record_feedback = AsyncMock(return_value=True)
            MockStore.return_value = mock_instance

            result = await record_feedback(
                decision_id="dec-123",
                agent="sentinel",
                feedback="approved",
                reasoning="Good",
            )

            assert result is True

    @pytest.mark.asyncio
    async def test_get_accuracy_function(self):
        """Test get_accuracy convenience function."""
        from ai_service.evaluation.metrics import get_accuracy

        with patch('ai_service.evaluation.metrics.DecisionStore') as MockStore:
            mock_instance = AsyncMock()
            mock_instance.get_accuracy = AsyncMock(return_value=0.92)
            MockStore.return_value = mock_instance

            result = await get_accuracy("sentinel", days=7)

            assert result == 0.92


class TestHealthCheck:
    """Test health_check function."""

    @pytest.mark.asyncio
    async def test_health_check_healthy(self):
        """Test health check when healthy."""
        from ai_service.evaluation.metrics import health_check

        with patch('ai_service.evaluation.metrics.DecisionStore') as MockStore:
            mock_instance = AsyncMock()
            mock_instance.get_decision_count = AsyncMock(return_value=100)
            MockStore.return_value = mock_instance

            result = await health_check()

            assert result["status"] == "healthy"
            assert result["total_decisions"] == 100

    @pytest.mark.asyncio
    async def test_health_check_unhealthy(self):
        """Test health check when unhealthy."""
        from ai_service.evaluation.metrics import health_check

        with patch('ai_service.evaluation.metrics.DecisionStore') as MockStore:
            mock_instance = AsyncMock()
            mock_instance.get_decision_count = AsyncMock(side_effect=Exception("Connection failed"))
            MockStore.return_value = mock_instance

            result = await health_check()

            assert result["status"] == "unhealthy"
            assert "error" in result


class TestKeyMaking:
    """Test DecisionStore key generation."""

    def test_make_key(self):
        """Test key generation format."""
        from ai_service.evaluation.metrics import DecisionStore

        store = DecisionStore()
        key = store._make_key("sentinel", "dec-123")

        assert key == "agent:decisions:sentinel:dec-123"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
