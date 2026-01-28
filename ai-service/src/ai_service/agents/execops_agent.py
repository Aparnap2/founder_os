"""ExecOps Intelligent Agentic System.

Context-aware, proactive, obedient vertical AI agent.
"""

import os
import json
import uuid
from datetime import datetime
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, field
from enum import Enum

from ai_service.llm.openrouter import OpenRouterClient, get_client


class EventType(Enum):
    PR_OPENED = "pr.opened"
    PR_UPDATED = "pr.updated"
    USER_DEPARTED = "user.departed"
    RESOURCE_IDLE = "resource.idle"
    BUDGET_ALERT = "budget.alert"
    SCHEDULE_SCAN = "schedule.scan"


class RiskLevel(Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ActionType(Enum):
    APPROVE = "approve"
    WARN = "warn"
    BLOCK = "block"
    SCAN = "scan"
    ALERT = "alert"
    REVOKE = "revoke"
    SHUTDOWN = "shutdown"
    LEARN = "learn"


@dataclass
class AgentDecision:
    decision_id: str
    action: ActionType
    reasoning: str
    confidence: float
    context_summary: str
    suggestions: List[str] = None


class ExecOpsAgent:
    """Intelligent agentic system with context, proactivity, and learning."""

    def __init__(self, llm_client: OpenRouterClient = None):
        self.llm = llm_client or get_client()
        self.conversations: Dict[str, List[Dict]] = {}
        self.decision_history: List[Dict] = []
        self.feedback_patterns: Dict[str, List[Dict]] = {}

        self.system_prompt = """You are ExecOps, an intelligent agentic AI system for SaaS operations.

Your traits:
1. CONTEXT AWARE - You remember and use past interactions, learn from patterns
2. PROACTIVE - You don't just react, you anticipate and suggest improvements
3. OBEDIENT - You follow human guidance and always explain your reasoning
4. RATIONAL - You assess risk before acting, explain confidence levels

When making decisions:
- Assess risk level (low/medium/high/critical)
- Explain your reasoning clearly
- Suggest proactive follow-up actions
- Acknowledge uncertainty

Current time: {current_time}"""

    def _get_prompt(self) -> str:
        return self.system_prompt.format(current_time=datetime.now().isoformat())

    async def process_event(self, event_type: str, event_data: Dict[str, Any]) -> AgentDecision:
        """Process an event and make intelligent decision."""
        decision_id = str(uuid.uuid4())[:8]

        # Build prompt with context
        context_info = ""
        if event_type in self.feedback_patterns:
            recent = self.feedback_patterns[event_type][-2:]
            context_info = "\n\nRecent human feedback: " + ", ".join(
                f"{fb['feedback']}" for fb in recent
            )

        prompt = f"""Event: {event_type}
Data: {json.dumps(event_data, indent=2)}{context_info}

Analyze and respond with ONLY valid JSON:
{{"risk_level": "...", "action": "...", "reasoning": "...", "confidence": 0.0-1.0, "suggestions": [...]}}

Action options: approve, warn, block, scan, alert, revoke, shutdown
Risk levels: low, medium, high, critical

Output ONLY JSON, no markdown."""

        result = await self.llm.chat(
            messages=[
                {"role": "system", "content": self._get_prompt()},
                {"role": "user", "content": prompt},
            ],
            max_tokens=300,
        )

        decision = self._parse_decision(result, decision_id, event_type, event_data)

        self.decision_history.append({
            "decision_id": decision.decision_id,
            "event_type": event_type,
            "action": decision.action.value,
            "reasoning": decision.reasoning,
        })

        return decision

    def _parse_decision(self, result: Dict, decision_id: str, event_type: str, event_data: Dict) -> AgentDecision:
        content = result.get("content", "")
        
        try:
            start = content.find("{")
            end = content.rfind("}") + 1
            if start >= 0 and end > start:
                parsed = json.loads(content[start:end])
                return AgentDecision(
                    decision_id=decision_id,
                    action=ActionType(parsed.get("action", "approve").lower()),
                    reasoning=parsed.get("reasoning", content[:200]),
                    confidence=parsed.get("confidence", 0.7),
                    context_summary=f"Event: {event_type}",
                    suggestions=parsed.get("suggestions", []),
                )
        except (json.JSONDecodeError, KeyError, TypeError):
            pass

        # Fallback - extract from text
        action = ActionType.APPROVE
        text = content.lower()
        if "block" in text or "reject" in text:
            action = ActionType.BLOCK
        elif "warn" in text:
            action = ActionType.WARN
        elif "scan" in text:
            action = ActionType.SCAN
        elif "revoke" in text:
            action = ActionType.REVOKE
        elif "shutdown" in text:
            action = ActionType.SHUTDOWN

        return AgentDecision(
            decision_id=decision_id,
            action=action,
            reasoning=content[:200],
            confidence=0.7,
            context_summary=f"Event: {event_type}",
            suggestions=[],
        )

    async def learn_from_feedback(self, decision_id: str, feedback: str, suggestion: str = None):
        """Learn from human feedback."""
        for d in self.decision_history:
            if d["decision_id"] == decision_id:
                event_type = d["event_type"]
                if event_type not in self.feedback_patterns:
                    self.feedback_patterns[event_type] = []
                self.feedback_patterns[event_type].append({
                    "decision_id": decision_id,
                    "feedback": feedback,
                    "suggestion": suggestion,
                    "timestamp": datetime.now().isoformat(),
                })
                self.feedback_patterns[event_type] = self.feedback_patterns[event_type][-10:]
                return {"learned": True, "event_type": event_type}
        return {"error": "Decision not found"}


if __name__ == "__main__":
    import asyncio

    async def test():
        agent = ExecOpsAgent()

        tests = [
            ("Valid PR", "pr.opened", {"pr_number": 123, "has_linear_issue": True}),
            ("No Linear", "pr.opened", {"pr_number": 124, "has_linear_issue": False}),
            ("User departed", "user.departed", {"user_email": "admin@co.com", "days_inactive": 90}),
            ("Idle resource", "resource.idle", {"resource_type": "ec2", "idle_hours": 48}),
        ]

        for name, event_type, data in tests:
            print(f"\n{name}:")
            decision = await agent.process_event(event_type, data)
            print(f"  Action: {decision.action.value}")
            print(f"  Confidence: {decision.confidence:.0%}")
            print(f"  Reasoning: {decision.reasoning[:100]}...")

    asyncio.run(test())
