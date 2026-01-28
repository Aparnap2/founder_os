"""LLM Evaluation Framework - Metrics and decision tracking.

Provides:
- Decision recording with feedback
- Accuracy calculation over time
- Confidence metrics
- A/B testing support

Usage:
    from ai_service.evaluation.metrics import (
        DecisionStore,
        MetricsCollector,
        record_decision,
        get_accuracy,
    )
"""

import json
import logging
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# =============================================================================
# Data Models
# =============================================================================

@dataclass
class DecisionRecord:
    """Record of an agent decision."""
    decision_id: str
    agent: str
    event_type: str
    action: str
    confidence: float
    reasoning: str
    context: Dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())

    # Feedback fields (populated later)
    feedback: Optional[str] = None
    feedback_reasoning: Optional[str] = None
    feedback_timestamp: Optional[str] = None

    def record_feedback(self, feedback: str, reasoning: str = None) -> None:
        """Record human feedback on this decision."""
        self.feedback = feedback
        self.feedback_reasoning = reasoning
        self.feedback_timestamp = datetime.now().isoformat()

    def to_dict(self) -> dict:
        """Serialize to dict."""
        return {
            "decision_id": self.decision_id,
            "agent": self.agent,
            "event_type": self.event_type,
            "action": self.action,
            "confidence": self.confidence,
            "reasoning": self.reasoning,
            "context": self.context,
            "timestamp": self.timestamp,
            "feedback": self.feedback,
            "feedback_reasoning": self.feedback_reasoning,
            "feedback_timestamp": self.feedback_timestamp,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "DecisionRecord":
        """Deserialize from dict."""
        return cls(
            decision_id=data["decision_id"],
            agent=data["agent"],
            event_type=data["event_type"],
            action=data["action"],
            confidence=data["confidence"],
            reasoning=data["reasoning"],
            context=data.get("context", {}),
            timestamp=data.get("timestamp", datetime.now().isoformat()),
            feedback=data.get("feedback"),
            feedback_reasoning=data.get("feedback_reasoning"),
            feedback_timestamp=data.get("feedback_timestamp"),
        )


@dataclass
class EvaluationMetrics:
    """Aggregated evaluation metrics."""
    agent: str
    total_decisions: int = 0
    correct_decisions: int = 0
    pending_feedback: int = 0
    average_confidence: float = 0.0
    last_updated: str = field(default_factory=lambda: datetime.now().isoformat())

    @property
    def accuracy(self) -> float:
        """Calculate accuracy."""
        if self.total_decisions - self.pending_feedback == 0:
            return 0.0
        return self.correct_decisions / (self.total_decisions - self.pending_feedback)

    def to_dict(self) -> dict:
        return {
            "agent": self.agent,
            "total_decisions": self.total_decisions,
            "correct_decisions": self.correct_decisions,
            "pending_feedback": self.pending_feedback,
            "accuracy": self.accuracy,
            "average_confidence": self.average_confidence,
            "last_updated": self.last_updated,
        }


# =============================================================================
# Decision Store (Redis-backed)
# =============================================================================

class DecisionStore:
    """Store and query decisions with Redis backend."""

    def __init__(self, redis_client=None):
        """Initialize decision store."""
        self._client = redis_client
        self._prefix = "agent:decisions:"

    async def _get_client(self):
        """Get Redis client."""
        if self._client is None:
            from ai_service.memory.redis_store import get_redis_client
            self._client = await get_redis_client()
        return self._client

    def _make_key(self, agent: str, decision_id: str) -> str:
        """Create Redis key for decision."""
        return f"{self._prefix}{agent}:{decision_id}"

    async def record_decision(
        self,
        decision_id: str,
        agent: str,
        event_type: str,
        action: str,
        confidence: float,
        reasoning: str,
        context: Dict = None,
    ) -> bool:
        """Record a new decision."""
        client = await self._get_client()

        record = DecisionRecord(
            decision_id=decision_id,
            agent=agent,
            event_type=event_type,
            action=action,
            confidence=confidence,
            reasoning=reasoning,
            context=context or {},
        )

        try:
            key = self._make_key(agent, decision_id)
            await client.set(key, json.dumps(record.to_dict(), default=str))
            logger.info(f"Recorded decision: {decision_id}")
            return True
        except Exception as e:
            logger.error(f"Failed to record decision: {e}")
            return False

    async def get_decision(self, agent: str, decision_id: str) -> Optional[DecisionRecord]:
        """Get a specific decision."""
        client = await self._get_client()

        try:
            key = self._make_key(agent, decision_id)
            data = await client.get(key)
            if data:
                return DecisionRecord.from_dict(json.loads(data))
            return None
        except Exception as e:
            logger.error(f"Failed to get decision: {e}")
            return None

    async def record_feedback(
        self,
        decision_id: str,
        agent: str,
        feedback: str,
        reasoning: str = None,
    ) -> bool:
        """Record feedback on a decision."""
        client = await self._get_client()

        try:
            key = self._make_key(agent, decision_id)
            data = await client.get(key)
            if data:
                record = DecisionRecord.from_dict(json.loads(data))
                record.record_feedback(feedback, reasoning)
                await client.set(key, json.dumps(record.to_dict(), default=str))
                logger.info(f"Recorded feedback for: {decision_id}")
                return True
            return False
        except Exception as e:
            logger.error(f"Failed to record feedback: {e}")
            return False

    async def get_accuracy(self, agent: str, days: int = 30) -> float:
        """Calculate accuracy for an agent over time."""
        client = await self._get_client()

        try:
            pattern = f"{self._prefix}{agent}:*"
            keys = await client.keys(pattern)

            correct = 0
            total = 0
            cutoff = datetime.now() - timedelta(days=days)

            for key in keys:
                data = await client.get(key)
                if data:
                    record = DecisionRecord.from_dict(json.loads(data))
                    # Skip decisions without feedback
                    if record.feedback is None:
                        continue
                    # Skip old decisions
                    if datetime.fromisoformat(record.timestamp) < cutoff:
                        continue

                    total += 1
                    if AccuracyCalculator.is_correct(record.action, record.feedback):
                        correct += 1

            if total == 0:
                return 0.0
            return correct / total

        except Exception as e:
            logger.error(f"Failed to calculate accuracy: {e}")
            return 0.0

    async def get_decision_count(self, agent: str = None) -> int:
        """Get total decision count."""
        client = await self._get_client()

        try:
            if agent:
                pattern = f"{self._prefix}{agent}:*"
            else:
                pattern = f"{self._prefix}*"

            keys = await client.keys(pattern)
            return len(keys)

        except Exception as e:
            logger.error(f"Failed to count decisions: {e}")
            return 0

    async def get_feedback_rate(self, agent: str) -> float:
        """Get percentage of decisions with feedback."""
        client = await _get_client()

        try:
            pattern = f"{self._prefix}{agent}:*"
            keys = await client.keys(pattern)

            with_feedback = 0
            for key in keys:
                data = await client.get(key)
                if data:
                    record = DecisionRecord.from_dict(json.loads(data))
                    if record.feedback is not None:
                        with_feedback += 1

            if not keys:
                return 0.0
            return with_feedback / len(keys)

        except Exception as e:
            logger.error(f"Failed to calculate feedback rate: {e}")
            return 0.0


# =============================================================================
# Accuracy Calculator
# =============================================================================

class AccuracyCalculator:
    """Calculate decision accuracy."""

    @staticmethod
    def is_correct(agent_action: str, feedback: str) -> bool:
        """Check if agent decision matches feedback.

        Correct decisions:
        - Agent: approve, Feedback: approved
        - Agent: block, Feedback: rejected

        Incorrect decisions:
        - Agent: approve, Feedback: rejected
        - Agent: block, Feedback: approved
        """
        # Normalize
        action = agent_action.lower().strip()
        fb = feedback.lower().strip()

        # Check for approval
        if action == "approve":
            return fb in ["approved", "approve", "correct", "yes"]
        # Check for block
        elif action == "block":
            return fb in ["rejected", "reject", "block", "incorrect", "no"]
        # For other actions, treat as correct if feedback matches
        return action == fb

    @staticmethod
    def calculate_from_records(records: List[DecisionRecord]) -> Dict[str, Any]:
        """Calculate metrics from a list of decision records."""
        total = len(records)
        if total == 0:
            return {"accuracy": 0.0, "correct": 0, "total": 0}

        correct = sum(1 for r in records if r.feedback and AccuracyCalculator.is_correct(r.action, r.feedback))
        with_feedback = sum(1 for r in records if r.feedback)
        avg_confidence = sum(r.confidence for r in records) / total if total > 0 else 0

        return {
            "accuracy": correct / with_feedback if with_feedback > 0 else 0.0,
            "correct": correct,
            "total": total,
            "with_feedback": with_feedback,
            "average_confidence": avg_confidence,
        }


# =============================================================================
# Metrics Collector
# =============================================================================

class MetricsCollector:
    """In-memory metrics collector for quick access."""

    def __init__(self):
        """Initialize metrics collector."""
        self._event_counts: Dict[str, int] = {}
        self._decisions: List[Dict] = []

    def record_event_type(self, event_type: str) -> None:
        """Record an event type occurrence."""
        self._event_counts[event_type] = self._event_counts.get(event_type, 0) + 1

    def record_decision(self, confidence: float) -> None:
        """Record a decision for confidence tracking."""
        self._decisions.append({
            "confidence": confidence,
            "timestamp": datetime.now(),
        })

    def get_event_type_counts(self) -> Dict[str, int]:
        """Get counts by event type."""
        return self._event_counts.copy()

    def get_average_confidence(self) -> float:
        """Calculate average confidence of recent decisions."""
        if not self._decisions:
            return 0.0

        # Only consider last 100 decisions
        recent = self._decisions[-100:]
        return sum(d["confidence"] for d in recent) / len(recent)

    def get_confidence_trend(self, window: int = 10) -> List[float]:
        """Get confidence trend for last N decisions."""
        recent = self._decisions[-window:]
        return [d["confidence"] for d in recent]


# =============================================================================
# Evaluation Reporter
# =============================================================================

class EvaluationReporter:
    """Generate evaluation reports."""

    def __init__(self, store: DecisionStore = None):
        """Initialize reporter."""
        self._store = store or DecisionStore()

    async def generate_report(self, agent: str = None) -> Dict[str, Any]:
        """Generate evaluation report.

        Args:
            agent: Optional agent name (None for all agents)

        Returns:
            Report dict with metrics
        """
        try:
            accuracy = await self._store.get_accuracy(agent or "all")
            total = await self._store.get_decision_count(agent)
            feedback_rate = await self._store.get_feedback_rate(agent) if agent else 0.0

            return {
                "agent": agent or "all",
                "generated_at": datetime.now().isoformat(),
                "metrics": {
                    "accuracy": round(accuracy, 3),
                    "total_decisions": total,
                    "feedback_rate": round(feedback_rate, 3),
                },
            }

        except Exception as e:
            logger.error(f"Failed to generate report: {e}")
            return {
                "error": str(e),
                "agent": agent or "all",
            }

    async def generate_trend_report(
        self,
        agent: str,
        periods: int = 7,
    ) -> Dict[str, Any]:
        """Generate trend report over time periods.

        Args:
            agent: Agent name
            periods: Number of time periods to analyze

        Returns:
            Trend report with daily accuracy
        """
        trends = []

        for i in range(periods):
            day = i
            accuracy = await self._store.get_accuracy(agent, days=day + 1)
            trends.append({
                "days_ago": day,
                "accuracy": round(accuracy, 3),
            })

        return {
            "agent": agent,
            "periods": periods,
            "trends": trends,
            "generated_at": datetime.now().isoformat(),
        }


# =============================================================================
# Convenience Functions
# =============================================================================

async def record_decision(
    decision_id: str,
    agent: str,
    event_type: str,
    action: str,
    confidence: float,
    reasoning: str,
    context: Dict = None,
) -> bool:
    """Record a decision with evaluation tracking."""
    store = DecisionStore()
    return await store.record_decision(
        decision_id=decision_id,
        agent=agent,
        event_type=event_type,
        action=action,
        confidence=confidence,
        reasoning=reasoning,
        context=context,
    )


async def record_feedback(
    decision_id: str,
    agent: str,
    feedback: str,
    reasoning: str = None,
) -> bool:
    """Record feedback on a decision."""
    store = DecisionStore()
    return await store.record_feedback(
        decision_id=decision_id,
        agent=agent,
        feedback=feedback,
        reasoning=reasoning,
    )


async def get_accuracy(agent: str, days: int = 30) -> float:
    """Get accuracy for an agent."""
    store = DecisionStore()
    return await store.get_accuracy(agent, days)


# =============================================================================
# Health Check
# =============================================================================

async def health_check() -> Dict[str, Any]:
    """Check evaluation system health."""
    try:
        store = DecisionStore()
        count = await store.get_decision_count()
        return {
            "status": "healthy",
            "total_decisions": count,
        }
    except Exception as e:
        return {
            "status": "unhealthy",
            "error": str(e),
        }


# =============================================================================
# Test
# =============================================================================

if __name__ == "__main__":
    import asyncio

    print("=" * 60)
    print("LLM EVALUATION FRAMEWORK - TEST")
    print("=" * 60)

    # Test accuracy calculator
    print("\nAccuracy Calculator:")
    print(f"  Approve/Approved: {AccuracyCalculator.is_correct('approve', 'approved')}")
    print(f"  Block/Rejected: {AccuracyCalculator.is_correct('block', 'rejected')}")
    print(f"  Approve/Rejected: {AccuracyCalculator.is_correct('approve', 'rejected')}")
    print(f"  Block/Approved: {AccuracyCalculator.is_correct('block', 'approved')}")

    # Test metrics collector
    print("\nMetrics Collector:")
    collector = MetricsCollector()
    collector.record_event_type("pr.opened")
    collector.record_event_type("pr.opened")
    collector.record_event_type("user.departed")
    collector.record_decision(0.9)
    collector.record_decision(0.8)
    print(f"  Event counts: {collector.get_event_type_counts()}")
    print(f"  Avg confidence: {collector.get_average_confidence():.2f}")

    # Test decision record
    print("\nDecision Record:")
    record = DecisionRecord(
        decision_id="test-123",
        agent="sentinel",
        event_type="pr.opened",
        action="approve",
        confidence=0.85,
        reasoning="Has Linear issue",
    )
    print(f"  Created: {record.decision_id}")
    record.record_feedback("approved", "Correct")
    print(f"  Feedback: {record.feedback}")

    print("\nTest complete!")
