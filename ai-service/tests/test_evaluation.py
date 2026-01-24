"""Test LLM Evaluation Framework - Unit tests.

Run with: python tests/test_evaluation.py
"""

import sys
sys.path.insert(0, 'src')

import asyncio
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from typing import Dict, Any, List


class TestDecisionRecord:
    """Test DecisionRecord dataclass."""

    def test_create_record(self):
        """Test creating a decision record."""
        from ai_service.evaluation.metrics import DecisionRecord

        record = DecisionRecord(
            decision_id="dec-123",
            agent="sentinel",
            event_type="pr.opened",
            action="approve",
            confidence=0.85,
            reasoning="Has Linear issue linked",
            context={"pr_number": 123},
        )

        assert record.decision_id == "dec-123"
        assert record.action == "approve"
        assert record.feedback is None  # Not yet received
        print("DecisionRecord create: PASS")

    def test_record_feedback(self):
        """Test recording feedback on a decision."""
        from ai_service.evaluation.metrics import DecisionRecord

        record = DecisionRecord(
            decision_id="dec-123",
            agent="sentinel",
            event_type="pr.opened",
            action="approve",
            confidence=0.85,
            reasoning="Has Linear issue linked",
        )

        record.record_feedback("approved", "Correct decision")

        assert record.feedback == "approved"
        assert record.feedback_reasoning == "Correct decision"
        print("DecisionRecord feedback: PASS")


class TestDecisionStore:
    """Test DecisionStore for metrics tracking."""

    def test_store_decision(self):
        """Test storing a decision."""
        from ai_service.evaluation.metrics import DecisionStore

        store = DecisionStore()

        # Mock Redis client
        store._client = AsyncMock()

        async def run():
            return await store.record_decision(
                decision_id="dec-456",
                agent="sentinel",
                event_type="pr.opened",
                action="block",
                confidence=0.75,
                reasoning="Missing Linear issue",
            )

        result = asyncio.run(run())
        assert result is True
        print("Store decision: PASS")


class TestAccuracyCalculator:
    """Test accuracy calculation logic."""

    def test_approve_accuracy(self):
        """Test accuracy when agent approved and human approved."""
        from ai_service.evaluation.metrics import AccuracyCalculator

        # Agent approved, human approved = correct
        is_correct = AccuracyCalculator.is_correct(
            agent_action="approve",
            feedback="approved",
        )
        assert is_correct is True
        print("Approve/Approved: PASS")

    def test_block_accuracy(self):
        """Test accuracy when agent blocked and human rejected."""
        from ai_service.evaluation.metrics import AccuracyCalculator

        # Agent blocked, human rejected = correct
        is_correct = AccuracyCalculator.is_correct(
            agent_action="block",
            feedback="rejected",
        )
        assert is_correct is True
        print("Block/Rejected: PASS")

    def test_wrong_approve(self):
        """Test wrong approval."""
        from ai_service.evaluation.metrics import AccuracyCalculator

        # Agent approved, human rejected = wrong
        is_correct = AccuracyCalculator.is_correct(
            agent_action="approve",
            feedback="rejected",
        )
        assert is_correct is False
        print("Approve/Rejected: FAIL (correct)")

    def test_wrong_block(self):
        """Test wrong block."""
        from ai_service.evaluation.metrics import AccuracyCalculator

        # Agent blocked, human approved = wrong
        is_correct = AccuracyCalculator.is_correct(
            agent_action="block",
            feedback="approved",
        )
        assert is_correct is False
        print("Block/Approved: FAIL (correct)")


class TestMetricsCollector:
    """Test metrics collection."""

    def test_record_event_type(self):
        """Test recording event type counts."""
        from ai_service.evaluation.metrics import MetricsCollector

        collector = MetricsCollector()

        collector.record_event_type("pr.opened")
        collector.record_event_type("pr.opened")
        collector.record_event_type("user.departed")

        counts = collector.get_event_type_counts()

        assert counts["pr.opened"] == 2
        assert counts["user.departed"] == 1
        print("Event type counts: PASS")

    def test_average_confidence(self):
        """Test average confidence calculation."""
        from ai_service.evaluation.metrics import MetricsCollector

        collector = MetricsCollector()

        collector.record_decision(0.9)
        collector.record_decision(0.8)
        collector.record_decision(0.7)

        avg = collector.get_average_confidence()
        assert abs(avg - 0.8) < 0.01
        print(f"Average confidence: PASS - {avg:.2f}")


class TestEvaluationReporter:
    """Test evaluation report generation."""

    def test_generate_report(self):
        """Test generating evaluation report."""
        from ai_service.evaluation.metrics import EvaluationReporter

        reporter = EvaluationReporter()

        # Create mock with proper async methods
        mock_store = AsyncMock()
        mock_store.get_accuracy = AsyncMock(return_value=0.85)
        mock_store.get_decision_count = AsyncMock(return_value=100)
        mock_store.get_feedback_rate = AsyncMock(return_value=0.5)
        reporter._store = mock_store

        async def run():
            return await reporter.generate_report(agent="sentinel")

        report = asyncio.run(run())

        assert "accuracy" in report["metrics"]
        assert "total_decisions" in report["metrics"]
        assert "feedback_rate" in report["metrics"]
        print(f"Report generated: PASS - accuracy {report['metrics']['accuracy']:.0%}")


class TestCalculateFromRecords:
    """Test calculating metrics from records."""

    def test_empty_records(self):
        """Test with empty records."""
        from ai_service.evaluation.metrics import AccuracyCalculator

        result = AccuracyCalculator.calculate_from_records([])
        assert result["accuracy"] == 0.0
        print("Empty records: PASS")

    def test_with_feedback(self):
        """Test with some feedback."""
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
        # Add feedback
        records[0].record_feedback("approved")
        records[1].record_feedback("rejected")

        result = AccuracyCalculator.calculate_from_records(records)

        assert result["accuracy"] == 1.0
        assert result["correct"] == 2
        print("Records with feedback: PASS")


def run_tests():
    """Run all tests."""
    print("=" * 60)
    print("LLM EVALUATION FRAMEWORK - TESTS")
    print("=" * 60)

    test_classes = [
        TestDecisionRecord,
        TestDecisionStore,
        TestAccuracyCalculator,
        TestMetricsCollector,
        TestEvaluationReporter,
        TestCalculateFromRecords,
    ]

    passed = 0
    failed = 0

    for test_class in test_classes:
        instance = test_class()
        methods = [m for m in dir(instance) if m.startswith("test_")]

        for method_name in methods:
            try:
                method = getattr(instance, method_name)
                method()
                passed += 1
            except Exception as e:
                failed += 1
                print(f"  FAIL: {method_name} - {e}")

    print(f"\nResults: {passed} passed, {failed} failed")
    print("=" * 60)

    return failed == 0


if __name__ == "__main__":
    success = run_tests()
    exit(0 if success else 1)
