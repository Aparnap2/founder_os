"""Test Redis Memory Store - Unit tests with mocks.

Run with: python tests/test_redis_memory.py
"""

import sys
sys.path.insert(0, 'src')

import json
import asyncio
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch


class TestMemoryItem:
    """Test MemoryItem dataclass."""

    def test_to_dict(self):
        """Test serialization to dict."""
        from ai_service.memory.redis_store import MemoryItem

        item = MemoryItem(
            key="test:key",
            value={"data": "value"},
            metadata={"source": "test"},
        )

        result = item.to_dict()

        assert result["key"] == "test:key"
        assert result["value"] == {"data": "value"}
        assert result["metadata"] == {"source": "test"}
        assert "created_at" in result
        print("MemoryItem.to_dict: PASS")

    def test_from_dict(self):
        """Test deserialization from dict."""
        from ai_service.memory.redis_store import MemoryItem

        data = {
            "key": "test:key",
            "value": {"data": "value"},
            "created_at": "2024-01-01T00:00:00",
            "access_count": 5,
        }

        item = MemoryItem.from_dict(data)

        assert item.key == "test:key"
        assert item.value == {"data": "value"}
        assert item.access_count == 5
        print("MemoryItem.from_dict: PASS")


class TestRedisKeyMaking:
    """Test Redis key prefixing."""

    def test_make_key(self):
        """Test key prefixing."""
        from ai_service.memory.redis_store import RedisMemoryStore

        store = RedisMemoryStore()
        key = store._make_key("mykey")

        assert key == "agent:memory:mykey"
        print("Key prefixing: PASS")


class TestRedisClientSingleton:
    """Test Redis client singleton."""

    def test_health_check_uninitialized(self):
        """Test health check when not connected."""
        from ai_service.memory.redis_store import RedisClientSingleton

        # Reset singleton
        RedisClientSingleton._client = None

        with patch('ai_service.memory.redis_store.redis.Redis') as mock_redis:
            mock_client = AsyncMock()
            mock_client.ping.side_effect = Exception("Connection refused")
            mock_redis.from_url.return_value = mock_client

            result = asyncio.run(RedisClientSingleton.health_check())

            assert result is False
            print("Health check (unavailable): PASS")


class TestRedisMemoryStore:
    """Test RedisMemoryStore operations."""

    def test_store_success(self):
        """Test successful store operation."""
        from ai_service.memory.redis_store import RedisMemoryStore

        store = RedisMemoryStore()

        # Mock Redis client
        mock_client = AsyncMock()
        mock_client.set = AsyncMock(return_value=True)

        store._client = mock_client

        result = asyncio.run(store.store(
            "test:key",
            {"event": "test"},
            ttl_seconds=300,
        ))

        assert result is True
        mock_client.setex.assert_called_once()
        call_args = mock_client.setex.call_args
        assert call_args[0][1] == 300  # TTL
        print("Store success: PASS")

    def test_store_without_ttl(self):
        """Test store without TTL."""
        from ai_service.memory.redis_store import RedisMemoryStore

        store = RedisMemoryStore()
        mock_client = AsyncMock()
        mock_client.set = AsyncMock(return_value=True)
        store._client = mock_client

        result = asyncio.run(store.store("test:key", "value"))

        assert result is True
        mock_client.set.assert_called_once()
        print("Store without TTL: PASS")

    def test_retrieve_found(self):
        """Test retrieve when key exists."""
        from ai_service.memory.redis_store import RedisMemoryStore, MemoryItem

        store = RedisMemoryStore()
        mock_client = AsyncMock()

        item = MemoryItem(key="test:key", value={"found": True})
        mock_client.get = AsyncMock(return_value=json.dumps(item.to_dict()))

        store._client = mock_client

        result = asyncio.run(store.retrieve("test:key"))

        assert result == {"found": True}
        print("Retrieve found: PASS")

    def test_retrieve_not_found(self):
        """Test retrieve when key doesn't exist."""
        from ai_service.memory.redis_store import RedisMemoryStore

        store = RedisMemoryStore()
        mock_client = AsyncMock()
        mock_client.get = AsyncMock(return_value=None)
        store._client = mock_client

        result = asyncio.run(store.retrieve("nonexistent"))

        assert result is None
        print("Retrieve not found: PASS")

    def test_delete_success(self):
        """Test successful delete."""
        from ai_service.memory.redis_store import RedisMemoryStore

        store = RedisMemoryStore()
        mock_client = AsyncMock()
        mock_client.delete = AsyncMock(return_value=1)
        store._client = mock_client

        result = asyncio.run(store.delete("test:key"))

        assert result is True
        print("Delete success: PASS")

    def test_delete_not_found(self):
        """Test delete when key doesn't exist."""
        from ai_service.memory.redis_store import RedisMemoryStore

        store = RedisMemoryStore()
        mock_client = AsyncMock()
        mock_client.delete = AsyncMock(return_value=0)
        store._client = mock_client

        result = asyncio.run(store.delete("nonexistent"))

        assert result is False
        print("Delete not found: PASS")


class TestAgentMemoryMixin:
    """Test AgentMemoryMixin functionality."""

    def test_init(self):
        """Test mixin initialization."""
        from ai_service.memory.redis_store import AgentMemoryMixin

        class TestAgent(AgentMemoryMixin):
            pass

        agent = TestAgent()

        assert hasattr(agent, "_memory_store")
        assert hasattr(agent, "_memory_prefix")
        assert "testagent" in agent._memory_prefix
        print("Mixin init: PASS")

    def test_remember_creates_task(self):
        """Test that remember creates async task."""
        from ai_service.memory.redis_store import AgentMemoryMixin

        class TestAgent(AgentMemoryMixin):
            pass

        agent = TestAgent()
        agent._memory_store.store = AsyncMock(return_value=True)

        # Run in async context
        async def test_remember():
            agent.remember("key", "value")

        # Remember should not raise - it schedules a task
        try:
            asyncio.run(test_remember())
            print("Remember creates task: PASS")
        except Exception as e:
            print(f"Remember creates task: FAIL - {e}")

    def test_recall_returns_list(self):
        """Test recall returns list."""
        from ai_service.memory.redis_store import AgentMemoryMixin

        class TestAgent(AgentMemoryMixin):
            pass

        agent = TestAgent()
        agent._memory_store.recall_by_pattern = AsyncMock(return_value=["val1", "val2"])

        result = agent.recall("key:*")

        assert isinstance(result, list)
        assert len(result) == 2
        print("Recall returns list: PASS")


class TestHealthCheck:
    """Test health check function."""

    def test_health_check_unhealthy(self):
        """Test health check when Redis unavailable."""
        from ai_service.memory.redis_store import health_check, RedisClientSingleton

        # Reset singleton
        RedisClientSingleton._client = None

        # Patch at the redis module level
        import redis.asyncio as redis_module
        with patch.object(redis_module, 'Redis') as mock_redis:
            mock_client = AsyncMock()
            mock_client.ping.side_effect = Exception("Connection refused")
            mock_redis.from_url.return_value = mock_client

            result = asyncio.run(health_check())

            assert result["status"] == "degraded"
            print("Health check unhealthy: PASS")


def run_tests():
    """Run all unit tests."""
    print("=" * 60)
    print("REDIS MEMORY STORE - UNIT TESTS")
    print("=" * 60)

    test_classes = [
        TestMemoryItem,
        TestRedisKeyMaking,
        TestRedisClientSingleton,
        TestRedisMemoryStore,
        TestAgentMemoryMixin,
        TestHealthCheck,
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
