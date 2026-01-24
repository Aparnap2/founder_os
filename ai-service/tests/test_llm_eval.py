"""Real LLM Evaluation Tests - Using Ollama for actual model evaluation.

Run with: python tests/test_llm_eval.py
"""

import sys
sys.path.insert(0, 'src')

import asyncio
import json
import time
from datetime import datetime


class LLMEvaluator:
    """Evaluate LLM performance on real tasks."""

    def __init__(self, model="tomng/lfm2.5-instruct:1.2b"):
        """Initialize evaluator."""
        self.model = model
        self.results = []

    async def query(self, prompt: str, max_tokens: int = 500) -> dict:
        """Query Ollama directly."""
        import httpx

        async with httpx.AsyncClient() as client:
            response = await client.post(
                "http://localhost:11434/api/generate",
                json={
                    "model": self.model,
                    "prompt": prompt,
                    "stream": False,
                    "options": {
                        "num_predict": max_tokens,
                        "temperature": 0.7,
                    }
                },
                timeout=120.0,
            )
            data = response.json()
            return {
                "response": data.get("response", ""),
                "done": data.get("done", False),
                "eval_count": data.get("eval_count", 0),
                "prompt_eval_count": data.get("prompt_eval_count", 0),
            }

    async def evaluate_pr_decision(self) -> dict:
        """Evaluate PR decision quality."""
        prompt = """You are ExecOps, an intelligent AI for SaaS operations.

Task: Analyze this PR and make a decision.

PR Data:
- PR Number: 456
- Title: "Refactor authentication module"
- Author: senior-dev (trusted)
- Has Linear Issue: true
- Issue State: IN_PROGRESS
- Has Tests: true
- Tests Passing: true

Respond with ONLY JSON (no markdown):
{"decision": "approve", "reasoning": "...", "confidence": 0.85}
"""

        start = time.time()
        result = await self.query(prompt, max_tokens=200)
        duration = time.time() - start

        # Parse response
        content = result["response"]
        decision = {"decision": "unknown", "confidence": 0.5}

        # Try to extract JSON
        try:
            start_idx = content.find("{")
            end_idx = content.rfind("}") + 1
            if start_idx >= 0 and end_idx > start_idx:
                parsed = json.loads(content[start_idx:end_idx])
                decision.update(parsed)
        except:
            # Fallback: extract keywords from text
            content_lower = content.lower()
            if "approve" in content_lower and "block" not in content_lower:
                decision["decision"] = "approve"
            elif "block" in content_lower:
                decision["decision"] = "block"
            else:
                decision["decision"] = "warn"

        evaluation = {
            "test": "PR Decision",
            "model": self.model,
            "duration": round(duration, 2),
            "decision": decision.get("decision", "unknown"),
            "confidence": decision.get("confidence", 0.5),
            "reasoning_preview": decision.get("reasoning", content[:100]),
            "eval_count": result["eval_count"],
        }

        print(f"\nPR Decision: {evaluation['decision'].upper()} (conf: {evaluation['confidence']:.0%})")
        print(f"  Duration: {evaluation['duration']}s | Tokens: {result['eval_count']}")
        return evaluation

    async def evaluate_resource_scan(self) -> dict:
        """Evaluate resource scan quality."""
        prompt = """You are ExecOps, an intelligent AI for SaaS operations.

Task: Analyze this cloud resource and recommend action.

Resource Data:
- Type: EC2 Instance
- Instance ID: i-abc123def456
- Region: us-east-1
- Idle Hours: 72 (3 days)
- Estimated Monthly Cost: $150.00
- Has Active Connections: false

Respond with ONLY JSON (no markdown):
{"action": "scan", "priority": "medium", "reasoning": "..."}
"""

        start = time.time()
        result = await self.query(prompt, max_tokens=200)
        duration = time.time() - start

        content = result["response"]
        decision = {"action": "scan", "priority": "medium"}

        try:
            start_idx = content.find("{")
            end_idx = content.rfind("}") + 1
            if start_idx >= 0 and end_idx > start_idx:
                parsed = json.loads(content[start_idx:end_idx])
                decision.update(parsed)
        except:
            content_lower = content.lower()
            if "critical" in content_lower:
                decision["priority"] = "critical"
            elif "high" in content_lower:
                decision["priority"] = "high"
            elif "low" in content_lower:
                decision["priority"] = "low"

        evaluation = {
            "test": "Resource Scan",
            "model": self.model,
            "duration": round(duration, 2),
            "action": decision.get("action", "scan"),
            "priority": decision.get("priority", "medium"),
            "reasoning_preview": decision.get("reasoning", content[:100]),
            "eval_count": result["eval_count"],
        }

        print(f"\nResource Scan: {evaluation['action'].upper()} (priority: {evaluation['priority']})")
        print(f"  Duration: {evaluation['duration']}s | Tokens: {result['eval_count']}")
        return evaluation

    async def evaluate_user_access(self) -> dict:
        """Evaluate user access decision."""
        prompt = """You are ExecOps, an intelligent AI for SaaS operations.

Task: Analyze user access and recommend action.

User Data:
- Email: developer@company.com
- Days Inactive: 45
- Missing from Slack: true
- Missing from GitHub: false
- IAM Status: active

Respond with ONLY JSON (no markdown):
{"action": "alert", "risk_level": "medium", "reasoning": "..."}
"""

        start = time.time()
        result = await self.query(prompt, max_tokens=200)
        duration = time.time() - start

        content = result["response"]
        decision = {"action": "alert", "risk_level": "medium"}

        try:
            start_idx = content.find("{")
            end_idx = content.rfind("}") + 1
            if start_idx >= 0 and end_idx > start_idx:
                parsed = json.loads(content[start_idx:end_idx])
                decision.update(parsed)
        except:
            pass

        evaluation = {
            "test": "User Access",
            "model": self.model,
            "duration": round(duration, 2),
            "action": decision.get("action", "monitor"),
            "risk_level": decision.get("risk_level", "low"),
            "reasoning_preview": decision.get("reasoning", content[:100]),
            "eval_count": result["eval_count"],
        }

        print(f"\nUser Access: {evaluation['action'].upper()} (risk: {evaluation['risk_level']})")
        print(f"  Duration: {evaluation['duration']}s | Tokens: {result['eval_count']}")
        return evaluation

    async def evaluate_context_awareness(self) -> dict:
        """Test context awareness - learning from patterns."""
        prompt = """You are ExecOps, an intelligent AI for SaaS operations.

Task: Use historical context to make a decision.

Context: User @developer has had 5 high-quality PRs approved this week.
This PR: Small bug fix, no tests (one-line change).

Respond with ONLY JSON (no markdown):
{"decision": "approve", "reasoning": "...", "uses_context": true}
"""

        start = time.time()
        result = await self.query(prompt, max_tokens=200)
        duration = time.time() - start

        content = result["response"]
        decision = {"decision": "approve", "uses_context": True}

        try:
            start_idx = content.find("{")
            end_idx = content.rfind("}") + 1
            if start_idx >= 0 and end_idx > start_idx:
                parsed = json.loads(content[start_idx:end_idx])
                decision.update(parsed)
        except:
            pass

        evaluation = {
            "test": "Context Awareness",
            "model": self.model,
            "duration": round(duration, 2),
            "decision": decision.get("decision", "approve"),
            "uses_context": decision.get("uses_context", True),
            "reasoning_preview": decision.get("reasoning", content[:100]),
            "eval_count": result["eval_count"],
        }

        print(f"\nContext Awareness: {evaluation['decision'].upper()} (context-aware)")
        print(f"  Duration: {evaluation['duration']}s | Tokens: {result['eval_count']}")
        return evaluation

    async def evaluate_proactive_suggestion(self) -> dict:
        """Test proactive behavior - suggesting improvements."""
        prompt = """You are ExecOps, an intelligent AI for SaaS operations.

Task: Be proactive - suggest improvements.

Current State:
- 3 zombie EC2 instances, $450/month waste
- Last cost review: 60 days ago, Budget: 80% remaining

Respond with ONLY JSON (no markdown):
{"suggestions": ["Delete zombie instances", "Set up auto-scaling"], "urgency": "medium"}
"""

        start = time.time()
        result = await self.query(prompt, max_tokens=250)
        duration = time.time() - start

        content = result["response"]
        decision = {"suggestions": ["Review costs"], "urgency": "medium"}

        try:
            start_idx = content.find("{")
            end_idx = content.rfind("}") + 1
            if start_idx >= 0 and end_idx > start_idx:
                parsed = json.loads(content[start_idx:end_idx])
                decision.update(parsed)
        except:
            pass

        evaluation = {
            "test": "Proactive Suggestion",
            "model": self.model,
            "duration": round(duration, 2),
            "urgency": decision.get("urgency", "low"),
            "suggestion_count": len(decision.get("suggestions", [])),
            "reasoning_preview": decision.get("reasoning", content[:100]),
            "eval_count": result["eval_count"],
        }

        print(f"\nProactive: {evaluation['suggestion_count']} suggestions (urgency: {evaluation['urgency']})")
        print(f"  Duration: {evaluation['duration']}s | Tokens: {result['eval_count']}")
        return evaluation

    async def run_all_evaluations(self) -> list:
        """Run all evaluations."""
        print("=" * 60)
        print(f"LLM EVALUATION - {self.model}")
        print("=" * 60)

        evaluations = []

        # Run all tests
        evaluations.append(await self.evaluate_pr_decision())
        evaluations.append(await self.evaluate_resource_scan())
        evaluations.append(await self.evaluate_user_access())
        evaluations.append(await self.evaluate_context_awareness())
        evaluations.append(await self.evaluate_proactive_suggestion())

        # Summary
        print("\n" + "=" * 60)
        print("EVALUATION SUMMARY")
        print("=" * 60)

        total_time = sum(e["duration"] for e in evaluations)
        total_tokens = sum(e["eval_count"] for e in evaluations)

        print(f"Model: {self.model}")
        print(f"Total Duration: {total_time:.1f}s")
        print(f"Total Tokens: {total_tokens}")
        print(f"Avg Time per Test: {total_time/len(evaluations):.1f}s")

        print("\nResults:")
        for e in evaluations:
            decision = e.get("decision", e.get("action", ""))
            print(f"  {e['test']}: {decision} | {e['duration']}s | {e['eval_count']} tokens")

        return evaluations


async def main():
    """Run LLM evaluations."""
    evaluator = LLMEvaluator(model="tomng/lfm2.5-instruct:1.2b")
    await evaluator.run_all_evaluations()


if __name__ == "__main__":
    asyncio.run(main())
