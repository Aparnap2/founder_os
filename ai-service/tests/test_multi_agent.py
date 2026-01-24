"""Multi-Agent System Tests - Quick version.

Run with: python tests/test_multi_agent.py
"""

import sys
sys.path.insert(0, 'src')

import asyncio
from ai_service.agents.multi_agent import (
    SupervisorAgent, SentinelAgent, HunterAgent, GuardAgent,
    AgentRole, MessageType, Task,
)


def test_sentinel_agent():
    """Test Sentinel agent exists."""
    agent = SentinelAgent()
    assert agent.role == AgentRole.SENTINEL
    print("Sentinel: Created correctly")
    return True


def test_hunter_agent():
    """Test Hunter agent exists."""
    agent = HunterAgent()
    assert agent.role == AgentRole.HUNTER
    print("Hunter: Created correctly")
    return True


def test_guard_agent():
    """Test Guard agent exists."""
    agent = GuardAgent()
    assert agent.role == AgentRole.GUARD
    print("Guard: Created correctly")
    return True


def test_supervisor_registration():
    """Test supervisor agent registration."""
    supervisor = SupervisorAgent()
    supervisor.register_agent(SentinelAgent())
    supervisor.register_agent(HunterAgent())
    supervisor.register_agent(GuardAgent())

    assert AgentRole.SENTINEL in supervisor.agents
    assert AgentRole.HUNTER in supervisor.agents
    assert AgentRole.GUARD in supervisor.agents
    print("Supervisor: 3 agents registered")
    return True


def test_agent_messaging():
    """Test agent-to-agent messaging."""
    sentinel = SentinelAgent()
    guard = GuardAgent()

    message = asyncio.run(sentinel.send_message(
        to_agent=AgentRole.GUARD,
        message_type=MessageType.ALERT,
        content={"alert": "test"},
    ))

    assert message.from_agent == "sentinel"
    assert message.to_agent == "guard"
    print("Messaging: Message sent correctly")
    return True


def test_task_creation():
    """Test task creation."""
    task = Task(
        id="test-123",
        task_type="analyze_pr",
        payload={"pr_number": 456},
        priority=1,
        requires_agents=[AgentRole.SENTINEL],
    )

    assert task.id == "test-123"
    assert task.requires_agents == [AgentRole.SENTINEL]
    print("Task: Created correctly")
    return True


def test_memory():
    """Test agent memory."""
    hunter = HunterAgent()
    hunter.remember("test_key", "test_value")
    recall = hunter.recall("test_key")

    assert recall == ["test_value"]
    print("Memory: Store and recall works")
    return True


async def _run_parallel_workflow():
    """Test parallel workflow execution."""
    supervisor = SupervisorAgent()
    supervisor.register_agent(SentinelAgent())
    supervisor.register_agent(HunterAgent())

    workflow = {
        "type": "parallel",
        "tasks": [
            {"task_type": "pr", "payload": {}, "agents": ["sentinel"]},
            {"task_type": "scan", "payload": {}, "agents": ["hunter"]},
        ],
    }

    result = await supervisor.coordinate_agents(workflow)
    assert result["workflow_id"]
    assert len(result["results"]) == 2
    print(f"Parallel: {len(result['results'])} tasks completed")
    return True


async def _run_sequential_workflow():
    """Test sequential workflow execution."""
    supervisor = SupervisorAgent()
    supervisor.register_agent(HunterAgent())
    supervisor.register_agent(GuardAgent())

    workflow = {
        "type": "sequential",
        "tasks": [
            {"task_type": "scan", "payload": {}, "agents": ["hunter"]},
            {"task_type": "check", "payload": {}, "agents": ["guard"]},
        ],
    }

    result = await supervisor.coordinate_agents(workflow)
    assert result["workflow_id"]
    assert len(result["results"]) == 2
    print(f"Sequential: {len(result['results'])} tasks completed")
    return True


async def _run_hierarchical_workflow():
    """Test hierarchical workflow execution."""
    supervisor = SupervisorAgent()
    supervisor.register_agent(SentinelAgent())
    supervisor.register_agent(HunterAgent())

    workflow = {
        "type": "hierarchical",
        "primary_agent": "sentinel",
        "secondary_agents": ["hunter"],
        "payload": {"pr_number": 999},
    }

    result = await supervisor.coordinate_agents(workflow)
    assert result["workflow_id"]
    assert result["type"] == "hierarchical"
    print("Hierarchical: Workflow executed")
    return True


async def _run_full_integration():
    """Full integration test."""
    supervisor = SupervisorAgent()
    supervisor.register_agent(SentinelAgent())
    supervisor.register_agent(HunterAgent())
    supervisor.register_agent(GuardAgent())

    workflow = {
        "type": "hierarchical",
        "primary_agent": "sentinel",
        "secondary_agents": ["hunter", "guard"],
        "payload": {"pr_number": 789},
    }

    result = await supervisor.coordinate_agents(workflow)
    assert result["workflow_id"]
    print("Integration: Hierarchical workflow executed")
    return True


def main():
    """Run all tests."""
    print("=" * 60)
    print("MULTI-AGENT SYSTEM TESTS")
    print("=" * 60)

    # Sync tests
    sync_tests = [
        ("Sentinel Agent", test_sentinel_agent),
        ("Hunter Agent", test_hunter_agent),
        ("Guard Agent", test_guard_agent),
        ("Supervisor Registration", test_supervisor_registration),
        ("Agent Messaging", test_agent_messaging),
        ("Task Creation", test_task_creation),
        ("Memory", test_memory),
    ]

    for name, test in sync_tests:
        try:
            result = test()
            print(f"{name}: {'PASS' if result else 'FAIL'}")
        except Exception as e:
            print(f"\n{name}: ERROR - {e}")
            result = False

    # Async tests - run in a single event loop
    async def run_all_async_tests():
        results = []
        results.append(("Parallel Workflow", await _run_parallel_workflow()))
        results.append(("Sequential Workflow", await _run_sequential_workflow()))
        results.append(("Hierarchical Workflow", await _run_hierarchical_workflow()))
        results.append(("Full Integration", await _run_full_integration()))
        return results

    try:
        async_results = asyncio.run(run_all_async_tests())
        for name, result in async_results:
            print(f"{name}: {'PASS' if result else 'FAIL'}")
    except Exception as e:
        print(f"\nAsync tests ERROR: {e}")

    print("\n" + "=" * 60)
    print("ALL TESTS COMPLETED")
    print("=" * 60)


if __name__ == "__main__":
    main()
