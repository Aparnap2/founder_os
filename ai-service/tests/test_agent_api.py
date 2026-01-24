"""Test ExecOps Agent API with curl."""

import sys
sys.path.insert(0, 'src')

import asyncio
from ai_service.agents.execops_agent import ExecOpsAgent

async def main():
    agent = ExecOpsAgent()

    print("=" * 60)
    print("EXECOPS AGENT - CURL EQUIVALENT TESTS")
    print("=" * 60)

    # Test events (simulating curl -X POST with JSON body)

    test_events = [
        {
            "name": "Valid PR (should APPROVE)",
            "event_type": "pr.opened",
            "data": {
                "pr_number": 123,
                "title": "Add user authentication",
                "author": "developer",
                "has_linear_issue": True,
                "issue_state": "IN_PROGRESS",
            }
        },
        {
            "name": "PR without Linear (should BLOCK)",
            "event_type": "pr.opened",
            "data": {
                "pr_number": 124,
                "title": "Quick fix",
                "author": "developer",
                "has_linear_issue": False,
            }
        },
        {
            "name": "Departed user (should REVOKE)",
            "event_type": "user.departed",
            "data": {
                "user_email": "admin@company.com",
                "missing_from": ["slack", "github"],
                "days_inactive": 90,
            }
        },
        {
            "name": "Idle resource (should SCAN)",
            "event_type": "resource.idle",
            "data": {
                "resource_type": "ec2",
                "instance_id": "i-123456",
                "idle_hours": 48,
                "estimated_cost": 50.00,
            }
        },
    ]

    for test in test_events:
        print(f"\n{test['name']}")
        print("-" * 40)

        decision = await agent.process_event(
            event_type=test["event_type"],
            event_data=test["data"],
        )

        print(f"Event: {test['event_type']}")
        print(f"Action: {decision.action.value.upper()}")
        print(f"Confidence: {decision.confidence:.0%}")
        print(f"Reasoning: {decision.reasoning[:150]}...")

        # Simulate human feedback
        if decision.action.value in ["approve", "warn"]:
            feedback = await agent.learn_from_feedback(
                decision_id=decision.decision_id,
                feedback="approved",
                reasoning="Agent decision was correct",
            )
            print(f"Feedback learned: {feedback['learned']}")

    print("\n" + "=" * 60)
    print("ALL TESTS COMPLETE")
    print("=" * 60)

    # Print curl equivalents
    print("\n" + "=" * 60)
    print("CURL EQUIVALENT COMMANDS")
    print("=" * 60)

    for test in test_events:
        json_body = json.dumps({
            "event_type": test["event_type"],
            "event_data": test["data"],
        }, indent=6)
        print(f"\n# {test['name']}")
        print(f"""curl -X POST http://localhost:8000/api/v1/agent/process \\
  -H "Content-Type: application/json" \\
  -d '{json_body[1:]}'""")

if __name__ == "__main__":
    import json
    asyncio.run(main())
