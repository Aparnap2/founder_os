"""Redis Memory Store - Persistent agent memory with Redis.

Provides:
- Key-value storage for agent memories
- Pattern-based recall
- TTL-based expiry
- Integration with existing agent classes

Usage:
    from ai_service.memory.redis_store import RedisMemoryStore, AgentMemoryMixin

    class MyAgent(AgentMemoryMixin):
        pass

    agent = MyAgent()
    agent.remember("key", "value")
    agent.recall("key")
"""

import json
import logging
import os
from datetime import datetime
from typing import Any, Dict, List, Optional
from dataclasses import dataclass, field

import redis.asyncio as redis

logger = logging.getLogger(__name__)


# Environment-based config
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6380")
REDIS_DB = int(os.getenv("REDIS_DB", "0"))


@dataclass
class MemoryItem:
    """A single memory item stored in Redis."""
    key: str
    value: Any
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    expires_at: Optional[str] = None
    access_count: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "value": self.value,
            "created_at": self.created_at,
            "expires_at": self.expires_at,
            "access_count": self.access_count,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "MemoryItem":
        return cls(
            key=data["key"],
            value=data["value"],
            created_at=data.get("created_at", datetime.now().isoformat()),
            expires_at=data.get("expires_at"),
            access_count=data.get("access_count", 0),
            metadata=data.get("metadata", {}),
        )


class RedisClientSingleton:
    """Redis client singleton for connection reuse."""

    _client: Optional[redis.Redis] = None

    @classmethod
    async def get_client(cls) -> redis.Redis:
        """Get or create Redis client."""
        if cls._client is None:
            cls._client = redis.Redis.from_url(
                REDIS_URL,
                db=REDIS_DB,
                decode_responses=True,
                socket_connect_timeout=5,
                socket_timeout=5,
            )
            logger.info(f"Redis client connected to {REDIS_URL}")
        return cls._client

    @classmethod
    async def close(cls) -> None:
        """Close the Redis client."""
        if cls._client:
            await cls._client.close()
            cls._client = None
            logger.info("Redis client closed")

    @classmethod
    async def health_check(cls) -> bool:
        """Check Redis connectivity."""
        try:
            client = await cls.get_client()
            await client.ping()
            return True
        except Exception as e:
            logger.error(f"Redis health check failed: {e}")
            return False


# Convenience function
async def get_redis_client() -> redis.Redis:
    """Get Redis client for direct access."""
    return await RedisClientSingleton.get_client()


class RedisMemoryStore:
    """Redis-backed memory store for agent memories.

    Features:
    - Store memories with optional TTL
    - Recall by exact key or pattern
    - Memory statistics and access tracking
    - Serialization of complex types
    """

    def __init__(self, client: redis.Redis = None):
        """Initialize memory store."""
        self._client = client
        self._prefix = "agent:memory:"

    async def _get_client(self) -> redis.Redis:
        """Get Redis client."""
        if self._client is None:
            self._client = await get_redis_client()
        return self._client

    def _make_key(self, key: str) -> str:
        """Create prefixed key."""
        return f"{self._prefix}{key}"

    async def store(
        self,
        key: str,
        value: Any,
        ttl_seconds: Optional[int] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Store a memory item.

        Args:
            key: Memory key (will be prefixed)
            value: Value to store (will be JSON serialized)
            ttl_seconds: Optional TTL in seconds
            metadata: Optional metadata dict

        Returns:
            True if stored successfully
        """
        client = await self._get_client()
        full_key = self._make_key(key)

        # Create memory item
        item = MemoryItem(
            key=full_key,
            value=value,
            metadata=metadata or {},
        )

        # Serialize
        serialized = json.dumps(item.to_dict(), default=str)

        try:
            if ttl_seconds:
                await client.setex(full_key, ttl_seconds, serialized)
            else:
                await client.set(full_key, serialized)

            logger.debug(f"Stored memory: {key}")
            return True

        except Exception as e:
            logger.error(f"Failed to store memory {key}: {e}")
            return False

    async def retrieve(self, key: str) -> Optional[Any]:
        """Retrieve a memory by key.

        Args:
            key: Memory key

        Returns:
            Stored value or None if not found
        """
        client = await self._get_client()
        full_key = self._make_key(key)

        try:
            data = await client.get(full_key)
            if data:
                item = MemoryItem.from_dict(json.loads(data))
                # Increment access count
                item.access_count += 1
                await client.set(full_key, json.dumps(item.to_dict(), default=str))
                return item.value

            return None

        except Exception as e:
            logger.error(f"Failed to retrieve memory {key}: {e}")
            return None

    async def recall_by_pattern(self, pattern: str) -> List[Any]:
        """Recall memories matching a pattern.

        Args:
            pattern: Glob pattern (e.g., "agent:memory:user1:*")

        Returns:
            List of matching values
        """
        client = await self._get_client()
        full_pattern = self._make_key(pattern)

        try:
            keys = await client.keys(full_pattern)
            results = []

            for key in keys:
                data = await client.get(key)
                if data:
                    item = MemoryItem.from_dict(json.loads(data))
                    results.append(item.value)

            logger.debug(f"Recalled {len(results)} memories matching {pattern}")
            return results

        except Exception as e:
            logger.error(f"Failed to recall by pattern {pattern}: {e}")
            return []

    async def delete(self, key: str) -> bool:
        """Delete a memory.

        Args:
            key: Memory key

        Returns:
            True if deleted
        """
        client = await self._get_client()
        full_key = self._make_key(key)

        try:
            result = await client.delete(full_key)
            return result > 0

        except Exception as e:
            logger.error(f"Failed to delete memory {key}: {e}")
            return False

    async def clear_pattern(self, pattern: str) -> int:
        """Clear all memories matching a pattern.

        Args:
            pattern: Glob pattern

        Returns:
            Number of keys deleted
        """
        client = await self._get_client()
        full_pattern = self._make_key(pattern)

        try:
            keys = await client.keys(full_pattern)
            if keys:
                return await client.delete(*keys)
            return 0

        except Exception as e:
            logger.error(f"Failed to clear pattern {pattern}: {e}")
            return 0

    async def get_stats(self) -> Dict[str, Any]:
        """Get memory store statistics.

        Returns:
            Dict with memory stats
        """
        client = await self._get_client()

        try:
            pattern = f"{self._prefix}*"
            keys = await client.keys(pattern)

            total_items = len(keys)
            total_memory = 0

            for key in keys[:100]:  # Sample first 100
                data = await client.get(key)
                if data:
                    total_memory += len(data)

            return {
                "total_items": total_items,
                "sample_memory_bytes": total_memory,
                "prefix": self._prefix,
            }

        except Exception as e:
            logger.error(f"Failed to get stats: {e}")
            return {}


class AgentMemoryMixin:
    """Mixin for adding Redis memory to agent classes.

    Provides remember(), recall(), and forget() methods
    that integrate with Redis memory store.
    """

    def __init__(self):
        """Initialize mixin with memory store."""
        self._memory_store = RedisMemoryStore()
        self._memory_prefix = f"{self.__class__.__name__.lower()}:"

    async def _save_memory(
        self,
        key: str,
        value: Any,
        ttl_seconds: Optional[int] = None,
    ) -> bool:
        """Save a memory item."""
        full_key = f"{self._memory_prefix}{key}"
        return await self._memory_store.store(
            full_key,
            value,
            ttl_seconds=ttl_seconds,
            metadata={"agent": self.__class__.__name__},
        )

    async def _load_memory(self, key: str) -> List[Any]:
        """Load memories by key prefix."""
        full_key = f"{self._memory_prefix}{key}"
        return await self._memory_store.recall_by_pattern(full_key)

    async def _delete_memory(self, key: str) -> bool:
        """Delete a memory."""
        full_key = f"{self._memory_prefix}{key}"
        return await self._memory_store.delete(full_key)

    def remember(
        self,
        key: str,
        value: Any,
        ttl_seconds: Optional[int] = None,
    ) -> None:
        """Remember something (async wrapper).

        Args:
            key: Memory key
            value: Value to remember
            ttl_seconds: Optional TTL
        """
        import asyncio

        asyncio.create_task(self._save_memory(key, value, ttl_seconds))

    def recall(self, key: str) -> List[Any]:
        """Recall memories by key (async wrapper).

        Args:
            key: Memory key or pattern

        Returns:
            List of remembered values
        """
        import asyncio

        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

        return loop.run_until_complete(self._load_memory(key))

    def forget(self, key: str) -> None:
        """Forget a memory (async wrapper).

        Args:
            key: Memory key to forget
        """
        import asyncio

        asyncio.create_task(self._delete_memory(key))

    async def remember_async(
        self,
        key: str,
        value: Any,
        ttl_seconds: Optional[int] = None,
    ) -> bool:
        """Remember something (async).

        Args:
            key: Memory key
            value: Value to remember
            ttl_seconds: Optional TTL

        Returns:
            True if stored successfully
        """
        return await self._save_memory(key, value, ttl_seconds)

    async def recall_async(self, key: str) -> List[Any]:
        """Recall memories by key (async).

        Args:
            key: Memory key or pattern

        Returns:
            List of remembered values
        """
        return await self._load_memory(key)

    async def forget_async(self, key: str) -> bool:
        """Forget a memory (async).

        Args:
            key: Memory key to forget

        Returns:
            True if deleted
        """
        return await self._delete_memory(key)


# =============================================================================
# Integration with existing agents
# =============================================================================

def enhance_agent_with_memory(agent_class):
    """Class decorator to add memory mixin to existing agent.

    Usage:
        @enhance_agent_with_memory
        class SentinelAgent:
            pass
    """
    class MemoryEnhancedAgent(AgentMemoryMixin, agent_class):
        pass

    MemoryEnhancedAgent.__name__ = agent_class.__name__
    MemoryEnhancedAgent.__qualname__ = agent_class.__qualname__

    return MemoryEnhancedAgent


# =============================================================================
# Health Check
# =============================================================================

async def health_check() -> Dict[str, Any]:
    """Check Redis memory store health.

    Returns:
        Health status dict
    """
    try:
        redis_healthy = await RedisClientSingleton.health_check()

        if redis_healthy:
            store = RedisMemoryStore()
            stats = await store.get_stats()

            return {
                "status": "healthy",
                "redis": "connected",
                "memory_items": stats.get("total_items", 0),
            }
        else:
            return {
                "status": "degraded",
                "redis": "disconnected",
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

    async def test_memory_store():
        """Test Redis memory store."""
        print("=" * 60)
        print("REDIS MEMORY STORE TEST")
        print("=" * 60)

        # Health check
        healthy = await RedisClientSingleton.health_check()
        print(f"Redis health: {'✓' if healthy else '✗'}")

        if not healthy:
            print("Skipping tests - Redis not available")
            return

        store = RedisMemoryStore()

        # Store test
        success = await store.store(
            "test:key1",
            {"event": "pr.opened", "data": {"pr": 123}},
            ttl_seconds=60,
        )
        print(f"Store test: {'✓' if success else '✗'}")

        # Retrieve test
        value = await store.retrieve("test:key1")
        print(f"Retrieve test: {'✓' if value else '✗'} - {value}")

        # Pattern recall
        results = await store.recall_by_pattern("test:*")
        print(f"Pattern recall: ✓ - found {len(results)} items")

        # Stats
        stats = await store.get_stats()
        print(f"Stats: {stats}")

        # Cleanup
        deleted = await store.clear_pattern("test:*")
        print(f"Cleanup: ✓ - deleted {deleted} items")

        await RedisClientSingleton.close()
        print("\nTest complete!")

    asyncio.run(test_memory_store())
