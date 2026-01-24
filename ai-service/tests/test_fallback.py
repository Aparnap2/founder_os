"""Test LLM Fallback and Circuit Breaker - Unit tests.

Run with: python tests/test_fallback.py
"""

import sys
sys.path.insert(0, 'src')

import asyncio
import time
from unittest.mock import AsyncMock, MagicMock, patch


class TestCircuitBreaker:
    """Test circuit breaker implementation."""

    def test_initial_state_closed(self):
        """Test circuit starts in closed state."""
        from ai_service.llm.fallback import CircuitBreaker, CircuitState

        cb = CircuitBreaker(failure_threshold=3, recovery_timeout=30)

        assert cb.state == CircuitState.CLOSED
        print("Initial state closed: PASS")

    def test_record_failure_opens_circuit(self):
        """Test circuit opens after threshold failures."""
        from ai_service.llm.fallback import CircuitBreaker, CircuitState

        cb = CircuitBreaker(failure_threshold=2, recovery_timeout=30)

        # Record failures in async context
        async def run():
            await cb.record_failure()
            assert cb.state == CircuitState.CLOSED
            await cb.record_failure()
            assert cb.state == CircuitState.OPEN

        asyncio.run(run())
        print("Circuit opens after threshold: PASS")

    def test_record_success_resets_circuit(self):
        """Test success resets failure count."""
        from ai_service.llm.fallback import CircuitBreaker, CircuitState

        cb = CircuitBreaker(failure_threshold=2, recovery_timeout=30)

        async def run():
            await cb.record_failure()
            await cb.record_success()

            assert cb.failure_count == 0
            assert cb.state == CircuitState.CLOSED

        asyncio.run(run())
        print("Success resets failure count: PASS")

    def test_call_rejected_when_open(self):
        """Test calls are rejected when circuit is open."""
        from ai_service.llm.fallback import CircuitBreaker, CircuitOpenError, CircuitState

        cb = CircuitBreaker(failure_threshold=1, recovery_timeout=30)

        async def run():
            await cb.record_failure()  # Opens circuit
            assert cb.state == CircuitState.OPEN

            try:
                await cb.allow_request()
                return False  # Should not reach here
            except CircuitOpenError:
                return True

        result = asyncio.run(run())
        assert result
        print("Call rejected when open: PASS")

    def test_half_open_after_timeout(self):
        """Test circuit goes to half-open after timeout."""
        from ai_service.llm.fallback import CircuitBreaker, CircuitState

        cb = CircuitBreaker(failure_threshold=1, recovery_timeout=0.1)  # Fast recovery

        async def run():
            await cb.record_failure()  # Opens circuit
            assert cb.state == CircuitState.OPEN

            # Wait for timeout
            time.sleep(0.2)

            # Try to allow request - should go to half_open
            result = await cb.allow_request()
            assert cb.state == CircuitState.HALF_OPEN
            return True

        result = asyncio.run(run())
        assert result
        print("Half-open after timeout: PASS")


class TestFallbackStrategy:
    """Test fallback strategy implementation."""

    def test_fallback_chain_execution(self):
        """Test fallback chain executes in order."""
        from ai_service.llm.fallback import FallbackStrategy

        calls = []

        async def primary():
            calls.append("primary")
            raise Exception("Primary failed")

        async def secondary():
            calls.append("secondary")
            return "secondary_result"

        async def tertiary():
            calls.append("tertiary")
            return "tertiary_result"

        strategy = FallbackStrategy([
            (primary, 1),
            (secondary, 1),
            (tertiary, 1),
        ])

        async def run_test():
            return await strategy.execute()

        result = asyncio.run(run_test())

        # Primary fails, secondary succeeds - so result is secondary_result
        assert result == "secondary_result", f"Expected secondary_result, got {result}"
        assert calls == ["primary", "secondary"], f"Calls: {calls}"
        print("Fallback chain execution: PASS")

    def test_no_fallback_raises_error(self):
        """Test when all fallbacks fail."""
        from ai_service.llm.fallback import FallbackStrategy, FallbackError

        async def fail():
            raise Exception("Always fails")

        strategy = FallbackStrategy([(fail, 1)])

        async def run_test():
            await strategy.execute()

        try:
            asyncio.run(run_test())
            assert False, "Should have raised FallbackError"
        except FallbackError:
            print("No fallback raises error: PASS")

    def test_primary_succeeds(self):
        """Test when primary succeeds."""
        from ai_service.llm.fallback import FallbackStrategy

        calls = []

        async def primary():
            calls.append("primary")
            return "success"

        async def secondary():
            calls.append("secondary")
            return "fallback"

        strategy = FallbackStrategy([(primary, 1), (secondary, 1)])

        async def run_test():
            return await strategy.execute()

        result = asyncio.run(run_test())

        assert result == "success"
        assert calls == ["primary"]  # Secondary never called
        print("Primary succeeds: PASS")


class TestRuleBasedFallback:
    """Test rule-based fallback when LLM is unavailable."""

    def test_rule_based_pr_decision(self):
        """Test rule-based PR decision."""
        from ai_service.llm.fallback import rule_based_pr_decision

        # Test case 1: Has Linear issue
        result = rule_based_pr_decision({
            "has_linear_issue": True,
            "has_tests": True,
            "author_trusted": True,
        })

        assert result["decision"] == "approve"
        assert result["score"] > 0.7
        print("Rule-based PR (has issue): PASS")

        # Test case 2: No Linear issue
        result = rule_based_pr_decision({
            "has_linear_issue": False,
            "has_tests": True,
            "author_trusted": True,
        })

        assert result["decision"] == "block"
        print("Rule-based PR (no issue): PASS")

    def test_rule_based_resource_scan(self):
        """Test rule-based resource scan."""
        from ai_service.llm.fallback import rule_based_resource_scan

        # Test idle resource
        result = rule_based_resource_scan({
            "idle_hours": 48,
            "estimated_cost": 100.0,
            "resource_type": "ec2",
        })

        assert result["action"] == "scan"
        assert result["priority"] == "medium"
        print("Rule-based resource scan: PASS")

    def test_rule_based_user_access(self):
        """Test rule-based user access check."""
        from ai_service.llm.fallback import rule_based_user_access

        # Test inactive user
        result = rule_based_user_access({
            "days_inactive": 90,
            "missing_from_slack": True,
            "missing_from_github": True,
        })

        assert result["action"] == "revoke"
        assert result["risk_level"] == "critical"
        print(f"Rule-based user access: PASS - {result['risk_level']}")


class TestResilientLLMClient:
    """Test resilient LLM client with fallback."""

    def test_rule_based_fallback_pr(self):
        """Test rule-based fallback for PR."""
        from ai_service.llm.fallback import ResilientLLMClient

        client = ResilientLLMClient()

        async def run_test():
            return await client._rule_based_fallback([
                {"role": "user", "content": '{"event_type": "pr.opened", "has_linear_issue": false}'}
            ])

        result = asyncio.run(run_test())

        assert "fallback" in result
        assert result["source"] == "rule_based"
        print("Rule-based fallback for PR: PASS")

    def test_rule_based_fallback_resource(self):
        """Test rule-based fallback for resource."""
        from ai_service.llm.fallback import ResilientLLMClient

        client = ResilientLLMClient()

        async def run_test():
            return await client._rule_based_fallback([
                {"role": "user", "content": '{"event_type": "resource.idle", "idle_hours": 100}'}
            ])

        result = asyncio.run(run_test())

        assert "fallback" in result
        print("Rule-based fallback for resource: PASS")

    def test_circuit_breaker_protection(self):
        """Test circuit breaker prevents cascading failures."""
        from ai_service.llm.fallback import ResilientLLMClient, CircuitBreaker, CircuitState

        client = ResilientLLMClient()
        client.circuit_breaker = CircuitBreaker(failure_threshold=2, recovery_timeout=300)
        client.openrouter_client = AsyncMock()
        client.openrouter_client.chat = AsyncMock(side_effect=Exception("Service down"))

        async def run_test():
            # Multiple rapid failures should open circuit
            for _ in range(3):
                try:
                    await client.chat(messages=[], use_fallback=False)
                except Exception:
                    pass

        asyncio.run(run_test())

        # Circuit should be open
        assert client.circuit_breaker.state == CircuitState.OPEN
        print("Circuit breaker protection: PASS")


def run_tests():
    """Run all tests."""
    print("=" * 60)
    print("LLM FALLBACK & CIRCUIT BREAKER - TESTS")
    print("=" * 60)

    test_classes = [
        TestCircuitBreaker,
        TestFallbackStrategy,
        TestResilientLLMClient,
        TestRuleBasedFallback,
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
