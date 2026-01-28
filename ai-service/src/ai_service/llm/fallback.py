"""LLM Fallback and Circuit Breaker - Resilient AI calls.

Provides:
- Circuit breaker pattern for preventing cascading failures
- Fallback chain (OpenRouter -> Ollama -> Rule-based)
- Rule-based responses when LLM is unavailable

Usage:
    from ai_service.llm.fallback import ResilientLLMClient, with_fallback

    client = ResilientLLMClient()
    result = await client.chat(messages=[...])
"""

import asyncio
import logging
import os
import time
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


# =============================================================================
# Circuit Breaker
# =============================================================================

class CircuitState(Enum):
    """Circuit breaker states."""
    CLOSED = "closed"  # Normal operation
    OPEN = "open"  # Failing, reject all requests
    HALF_OPEN = "half_open"  # Testing if service recovered


class CircuitOpenError(Exception):
    """Raised when circuit breaker is open."""
    pass


class CircuitBreaker:
    """Circuit breaker for preventing cascading failures.

    Implements the circuit breaker pattern:
    - CLOSED: Normal operation, count failures
    - OPEN: Too many failures, reject all requests
    - HALF_OPEN: Allow limited requests to test recovery
    """

    def __init__(
        self,
        failure_threshold: int = 3,
        recovery_timeout: float = 30.0,
        half_open_success_threshold: int = 1,
    ):
        """Initialize circuit breaker.

        Args:
            failure_threshold: Failures before opening circuit
            recovery_timeout: Seconds before attempting recovery
            half_open_success_threshold: Successes needed in half-open to close
        """
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.half_open_success_threshold = half_open_success_threshold

        self.state = CircuitState.CLOSED
        self.failure_count = 0
        self.success_count = 0
        self.last_failure_time: Optional[float] = None
        self._lock = asyncio.Lock()

    async def record_failure(self) -> None:
        """Record a failure and potentially open circuit."""
        async with self._lock:
            self.failure_count += 1
            self.last_failure_time = time.time()

            if self.failure_count >= self.failure_threshold:
                self.state = CircuitState.OPEN
                logger.warning(
                    f"Circuit breaker OPEN after {self.failure_count} failures"
                )

    async def record_success(self) -> None:
        """Record a success and potentially close circuit."""
        async with self._lock:
            if self.state == CircuitState.HALF_OPEN:
                self.success_count += 1
                if self.success_count >= self.half_open_success_threshold:
                    self._reset()
                    logger.info("Circuit breaker CLOSED (recovered)")
            else:
                # Reset failure count on success in CLOSED state
                self.failure_count = 0

    def _reset(self) -> None:
        """Reset circuit breaker to closed state."""
        self.state = CircuitState.CLOSED
        self.failure_count = 0
        self.success_count = 0
        self.last_failure_time = None

    async def allow_request(self) -> bool:
        """Check if request should be allowed.

        Returns:
            True if request allowed, raises CircuitOpenError if not
        """
        async with self._lock:
            if self.state == CircuitState.CLOSED:
                return True

            if self.state == CircuitState.OPEN:
                # Check if recovery timeout has passed
                if self.last_failure_time:
                    elapsed = time.time() - self.last_failure_time
                    if elapsed >= self.recovery_timeout:
                        self.state = CircuitState.HALF_OPEN
                        self.success_count = 0
                        logger.info("Circuit breaker HALF_OPEN (testing recovery)")
                        return True
                raise CircuitOpenError(
                    f"Circuit breaker OPEN for {self.state.value}"
                )

            # HALF_OPEN - allow single request
            return True

    def get_state(self) -> Dict[str, Any]:
        """Get circuit breaker state."""
        return {
            "state": self.state.value,
            "failure_count": self.failure_count,
            "success_count": self.success_count,
            "last_failure": self.last_failure_time,
        }


# =============================================================================
# Fallback Strategy
# =============================================================================

FallbackFunction = Callable[..., Any]


class FallbackError(Exception):
    """Raised when all fallbacks fail."""
    pass


class FallbackStrategy:
    """Chain of fallbacks with retry logic.

    Executes functions in order until one succeeds.
    """

    def __init__(self, fallbacks: List[Tuple[FallbackFunction, int]]):
        """Initialize fallback chain.

        Args:
            fallbacks: List of (function, max_retries) tuples
        """
        self.fallbacks = fallbacks

    async def execute(self) -> Any:
        """Execute fallback chain.

        Returns:
            Result from first successful function

        Raises:
            FallbackError: If all functions fail
        """
        last_error = None

        for i, (func, max_retries) in enumerate(self.fallbacks):
            for attempt in range(max_retries):
                try:
                    if asyncio.iscoroutinefunction(func):
                        return await func()
                    else:
                        return func()

                except Exception as e:
                    last_error = e
                    logger.warning(
                        f"Fallback {i+1} attempt {attempt+1} failed: {e}"
                    )
                    await asyncio.sleep(0.1 * (attempt + 1))  # Exponential backoff

        raise FallbackError(f"All fallbacks failed: {last_error}")


# =============================================================================
# Resilient LLM Client
# =============================================================================

class ResilientLLMClient:
    """LLM client with circuit breaker and fallback.

    Primary: OpenRouter API
    Fallback: Ollama (local)
    Final Fallback: Rule-based responses
    """

    def __init__(
        self,
        openrouter_client=None,
        ollama_client=None,
        circuit_breaker: CircuitBreaker = None,
    ):
        """Initialize resilient client."""
        self.openrouter_client = openrouter_client
        self.ollama_client = ollama_client
        self.circuit_breaker = circuit_breaker or CircuitBreaker(
            failure_threshold=3,
            recovery_timeout=30.0,
        )

    def _get_openrouter_client(self):
        """Get or create OpenRouter client."""
        if self.openrouter_client is None:
            from ai_service.llm.openrouter import get_client
            self.openrouter_client = get_client()
        return self.openrouter_client

    def _get_ollama_client(self):
        """Get or create Ollama client."""
        if self.ollama_client is None:
            # Import Ollama client when needed
            try:
                from ai_service.llm.ollama import get_client
                self.ollama_client = get_client()
            except ImportError:
                pass
        return self.ollama_client

    async def chat(
        self,
        messages: List[Dict[str, str]],
        model: str = None,
        temperature: float = 0.7,
        max_tokens: int = 1000,
        use_fallback: bool = True,
    ) -> Dict[str, Any]:
        """Chat with fallback support.

        Args:
            messages: Conversation messages
            model: Model name (optional)
            temperature: Sampling temperature
            max_tokens: Max tokens in response
            use_fallback: Whether to use fallbacks

        Returns:
            Dict with 'content' and metadata
        """
        # Check circuit breaker
        await self.circuit_breaker.allow_request()

        try:
            # Try OpenRouter first
            client = self._get_openrouter_client()
            result = await client.chat(
                messages=messages,
                model=model,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            await self.circuit_breaker.record_success()
            return result

        except CircuitOpenError:
            # Circuit is open, skip to fallbacks
            raise

        except Exception as e:
            await self.circuit_breaker.record_failure()
            logger.warning(f"OpenRouter failed: {e}")

            if not use_fallback:
                raise

            # Try Ollama fallback
            try:
                ollama_client = self._get_ollama_client()
                if ollama_client:
                    result = await ollama_client.chat(
                        messages=messages,
                        model=model,
                        temperature=temperature,
                        max_tokens=max_tokens,
                    )
                    await self.circuit_breaker.record_success()
                    return {
                        **result,
                        "source": "ollama",
                        "fallback": True,
                    }
            except Exception as ollama_error:
                logger.warning(f"Ollama fallback failed: {ollama_error}")

            # Final fallback: Rule-based response
            return await self._rule_based_fallback(messages)

    async def _rule_based_fallback(self, messages: str) -> Dict[str, Any]:
        """Generate rule-based fallback when LLM is unavailable."""
        # Extract context from messages
        context = self._extract_context(messages)

        # Route to appropriate rule-based handler
        if "pr" in context.get("event_type", "").lower():
            result = rule_based_pr_decision(context)
        elif "resource" in context.get("event_type", "").lower():
            result = rule_based_resource_scan(context)
        elif "user" in context.get("event_type", "").lower():
            result = rule_based_user_access(context)
        else:
            result = rule_based_default(context)

        return {
            "content": str(result),
            "source": "rule_based",
            "fallback": True,
            "confidence": 0.5,
        }

    def _extract_context(self, messages: List[Dict]) -> Dict[str, Any]:
        """Extract context from messages for rule-based fallback."""
        context = {}

        # Last user message content
        for msg in reversed(messages):
            if msg.get("role") == "user":
                content = msg.get("content", "")
                # Try to extract JSON
                try:
                    import json
                    start = content.find("{")
                    if start >= 0:
                        data = json.loads(content[start:])
                        context.update(data)
                except:
                    pass
                break

        return context


# =============================================================================
# Rule-Based Fallbacks
# =============================================================================

def rule_based_pr_decision(pr_data: Dict) -> Dict[str, Any]:
    """Rule-based PR decision when LLM unavailable.

    Rules:
    - Must have Linear issue linked
    - Must have tests
    - Trusted author preferred
    """
    has_linear = pr_data.get("has_linear_issue", False)
    has_tests = pr_data.get("has_tests", False)
    trusted = pr_data.get("author_trusted", False)
    changes_safe = pr_data.get("changes_safe", True)

    score = 0
    reasons = []

    if has_linear:
        score += 0.4
        reasons.append("Has Linear issue")
    else:
        score -= 0.5
        reasons.append("Missing Linear issue")

    if has_tests:
        score += 0.3
        reasons.append("Has tests")
    else:
        score -= 0.2
        reasons.append("Missing tests")

    if trusted:
        score += 0.2
        reasons.append("Trusted author")

    if changes_safe:
        score += 0.1
    else:
        score -= 0.3
        reasons.append("Unsafe changes")

    decision = "approve" if score >= 0.6 else "block" if score < 0.3 else "warn"

    return {
        "decision": decision,
        "score": round(score, 2),
        "reasons": reasons,
        "confidence": 0.6,
        "source": "rule_based",
    }


def rule_based_resource_scan(resource_data: Dict) -> Dict[str, Any]:
    """Rule-based resource scan when LLM unavailable."""
    idle_hours = resource_data.get("idle_hours", 0)
    cost = resource_data.get("estimated_cost", 0)
    resource_type = resource_data.get("resource_type", "unknown")

    priority = "low"
    if idle_hours > 168:  # 1 week
        priority = "critical"
    elif idle_hours > 72:  # 3 days
        priority = "high"
    elif idle_hours > 24:
        priority = "medium"

    action = "scan"
    if cost > 500 and priority in ("high", "critical"):
        action = "warn"

    return {
        "action": action,
        "priority": priority,
        "idle_hours": idle_hours,
        "estimated_cost": cost,
        "resource_type": resource_type,
        "confidence": 0.7,
        "source": "rule_based",
    }


def rule_based_user_access(user_data: Dict) -> Dict[str, Any]:
    """Rule-based user access check when LLM unavailable."""
    days_inactive = user_data.get("days_inactive", 0)
    missing_slack = user_data.get("missing_from_slack", False)
    missing_github = user_data.get("missing_from_github", False)

    risk_level = "low"
    action = "monitor"

    # Check inactivity first (most critical)
    if days_inactive >= 90:
        risk_level = "critical"
        action = "revoke"
    elif days_inactive >= 60:
        risk_level = "high"
        action = "alert"
    elif days_inactive >= 30:
        risk_level = "medium"
        action = "warn"

    # Missing from both systems escalates risk
    if missing_slack and missing_github:
        if risk_level in ("low", "medium"):
            risk_level = "high"
            action = "alert"
        elif risk_level == "high":
            action = "revoke"  # Escalate to revoke if already high
            risk_level = "critical"

    return {
        "action": action,
        "risk_level": risk_level,
        "days_inactive": days_inactive,
        "missing": [k for k in ["slack", "github"] if user_data.get(f"missing_from_{k}")],
        "confidence": 0.8,
        "source": "rule_based",
    }


def rule_based_default(context: Dict) -> Dict[str, Any]:
    """Default rule-based response."""
    return {
        "action": "escalate",
        "reason": "Unable to process automatically",
        "confidence": 0.3,
        "source": "rule_based",
    }


# =============================================================================
# Decorators
# =============================================================================

def with_resilience(fallbacks: List[Tuple[Callable, int]] = None):
    """Decorator to add fallback and circuit breaker to functions.

    Usage:
        @with_resilience([
            (primary_func, 2),
            (fallback_func, 1),
        ])
        async def my_function():
            ...
    """
    def decorator(func):
        circuit = CircuitBreaker()
        strategy = FallbackStrategy(fallbacks or [])

        async def wrapper(*args, **kwargs):
            await circuit.allow_request()

            try:
                result = await func(*args, **kwargs)
                await circuit.record_success()
                return result
            except Exception as e:
                await circuit.record_failure()
                if strategy.fallbacks:
                    return await strategy.execute()
                raise

        return wrapper
    return decorator


# =============================================================================
# Health Check
# =============================================================================

async def health_check() -> Dict[str, Any]:
    """Check fallback system health."""
    from ai_service.memory.redis_store import RedisClientSingleton

    try:
        redis_ok = await RedisClientSingleton.health_check()
    except:
        redis_ok = False

    return {
        "status": "healthy" if redis_ok else "degraded",
        "redis": "connected" if redis_ok else "disconnected",
    }


# =============================================================================
# Test
# =============================================================================

if __name__ == "__main__":
    import json

    print("=" * 60)
    print("FALLBACK & CIRCUIT BREAKER - TEST")
    print("=" * 60)

    # Test circuit breaker
    cb = CircuitBreaker(failure_threshold=2, recovery_timeout=1)
    print(f"Initial state: {cb.state.value}")

    asyncio.run(cb.record_failure())
    print(f"After 1 failure: {cb.state.value}")

    asyncio.run(cb.record_failure())
    print(f"After 2 failures: {cb.state.value}")

    try:
        asyncio.run(cb.allow_request())
    except:
        print("Request rejected: PASS")

    # Test rule-based fallback
    pr_data = {
        "has_linear_issue": True,
        "has_tests": True,
        "author_trusted": True,
    }
    result = rule_based_pr_decision(pr_data)
    print(f"\nRule-based PR: {result['decision']} (score: {result['score']})")

    pr_data = {"has_linear_issue": False}
    result = rule_based_pr_decision(pr_data)
    print(f"Rule-based PR (no issue): {result['decision']}")

    resource_data = {
        "idle_hours": 48,
        "estimated_cost": 100,
        "resource_type": "ec2",
    }
    result = rule_based_resource_scan(resource_data)
    print(f"Rule-based resource: {result['action']} ({result['priority']})")

    user_data = {
        "days_inactive": 90,
        "missing_from_slack": True,
        "missing_from_github": True,
    }
    result = rule_based_user_access(user_data)
    print(f"Rule-based user: {result['action']} ({result['risk_level']})")

    print("\nTest complete!")
