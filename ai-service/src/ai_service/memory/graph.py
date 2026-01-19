"""Raw Neo4j GraphService for OpsMate.

Extends Sentinel graph with AWS resources, developer activity,
and cost optimization context.

Connection:
    - URI: bolt://localhost:7687
    - Auth: neo4j/founderos_secret
"""

import logging
from typing import Any, Optional
from contextlib import asynccontextmanager
from datetime import datetime, timedelta

from neo4j import AsyncGraphDatabase

logger = logging.getLogger(__name__)


# Default Neo4j connection settings
import os

NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "founderos_secret")


class GraphService:
    """Raw Neo4j Cypher queries for OpsMate.

    Provides:
    - Sentinel: PR -> Issue linking (IMPLEMENTS relationship)
    - Watchman: Developer activity, instance management
    - Hunter: Zombie resource tracking
    - Guard: Access monitoring

    Replaces Graphiti for custom relationship queries.
    """

    def __init__(
        self,
        uri: str = NEO4J_URI,
        user: str = NEO4J_USER,
        password: str = NEO4J_PASSWORD,
    ) -> None:
        """Initialize Neo4j connection."""
        self._uri = uri
        self._user = user
        self._password = password
        self._driver = AsyncGraphDatabase.driver(uri, auth=(user, password))
        logger.info(f"GraphService initialized with {uri}")

    async def close(self) -> None:
        """Close Neo4j connection."""
        if self._driver:
            await self._driver.close()
            logger.info("GraphService connection closed")

    @asynccontextmanager
    async def session(self):
        """Context manager for Neo4j session."""
        async with self._driver.session() as session:
            yield session

    async def query(self, cypher: str, **params) -> list[dict[str, Any]]:
        """Execute raw Cypher query."""
        async with self.session() as session:
            result = await session.run(cypher, **params)
            return [dict(record) async for record in result]

    # ==========================================================================
    # Sentinel-Specific Queries (PR Compliance)
    # ==========================================================================

    async def link_pr_to_issue(self, pr_id: str, issue_id: str) -> dict:
        """Create PR -> IMPLEMENTS -> Issue relationship."""
        result = await self.query("""
            MERGE (p:PR {id: $pr_id})
            MERGE (i:Issue {id: $issue_id})
            MERGE (p)-[r:IMPLEMENTS]->(i)
            RETURN p.id as pr_id, i.id as issue_id, type(r) as relationship
        """, pr_id=pr_id, issue_id=issue_id)

        logger.info(f"Linked PR {pr_id} -> IMPLEMENTS -> Issue {issue_id}")
        return result[0] if result else {}

    async def get_issue_context(self, issue_id: str) -> dict | None:
        """Fetch issue context for PR review."""
        results = await self.query("""
            MATCH (i:Issue {id: $id})
            OPTIONAL MATCH (i)<-[:LINKED_TO]-(c:Comment)
            OPTIONAL MATCH (i)-[:HAS_LABEL]->(l:Label)
            RETURN i {
                .id, .title, .state, .description, .priority, .created_at
            } as issue,
                   labels: collect(DISTINCT l.name) as labels,
                   comment_count: count(DISTINCT c) as comment_count
        """, id=issue_id)

        return results[0] if results else None

    async def get_pr_context(self, pr_id: str) -> dict | None:
        """Fetch PR and its linked issue context."""
        results = await self.query("""
            MATCH (p:PR {id: $id})
            OPTIONAL MATCH (p)-[:IMPLEMENTS]->(i:Issue)
            OPTIONAL MATCH (i)<-[:LINKED_TO]-(c:Comment)
            OPTIONAL MATCH (i)-[:HAS_LABEL]->(l:Label)
            RETURN p {
                .id, .title, .number, .author, .url, .state
            } as pr,
                   i {.id, .title, .state, .description} as issue,
                   collect(DISTINCT l.name) as issue_labels,
                   count(DISTINCT c) as issue_comments
        """, id=pr_id)

        return results[0] if results else None

    async def get_pr_risk_score(self, pr_id: str) -> float:
        """Calculate risk score based on graph context."""
        results = await self.query("""
            MATCH (p:PR {id: $id})
            OPTIONAL MATCH (p)-[:IMPLEMENTS]->(i:Issue)
            WITH p, i,
                 CASE WHEN i IS NULL THEN 1 ELSE 0 END as no_issue,
                 CASE WHEN i.state = 'BACKLOG' THEN 0.3 ELSE 0 END as state_risk,
                 CASE WHEN exists((i)-[:HAS_LABEL]->(:Label {name: 'Needs Spec'})) THEN 0.4 ELSE 0 END as spec_risk,
                 CASE WHEN exists((i)-[:HAS_LABEL]->(:Label {name: 'VIP'})) THEN -0.2 ELSE 0 END as vip_bonus
            RETURN no_issue + state_risk + spec_risk + vip_bonus as risk_score
            LIMIT 1
        """, id=pr_id)

        if results:
            score = float(results[0].get("risk_score", 0.0))
            return max(0.0, min(1.0, score))

        return 0.5

    # ==========================================================================
    # Watchman Queries (Developer Activity)
    # ==========================================================================

    async def record_commit(
        self,
        developer_id: str,
        developer_name: str,
        repo_name: str,
        commit_sha: str,
        timestamp: datetime,
    ) -> dict:
        """Record a commit from a developer."""
        result = await self.query("""
            MERGE (d:Developer {id: $developer_id})
            SET d.name = $developer_name, d.last_commit = timestamp()
            MERGE (r:Repo {name: $repo_name})
            MERGE (c:Commit {id: $commit_sha})
            SET c.timestamp = $timestamp
            MERGE (d)-[:COMMITTED]->(c)
            MERGE (c)-[:IN_REPO]->(r)
            RETURN d.id as developer_id, r.name as repo, c.id as commit
        """,
            developer_id=developer_id,
            developer_name=developer_name,
            repo_name=repo_name,
            commit_sha=commit_sha,
            timestamp=timestamp.isoformat(),
        )

        return result[0] if result else {}

    async def get_active_developers(
        self,
        minutes: int = 30,
    ) -> list[dict[str, Any]]:
        """Get developers who have committed recently.

        Args:
            minutes: Look back period

        Returns:
            List of active developers with their last commit time
        """
        cutoff = datetime.now() - timedelta(minutes=minutes)

        results = await self.query("""
            MATCH (d:Developer)-[:COMMITTED]->(c:Commit)
            WHERE c.timestamp >= $cutoff
            RETURN d.id as id, d.name as name,
                   c.id as commit_id,
                   c.timestamp as commit_time
            ORDER BY c.timestamp DESC
        """, cutoff=cutoff.isoformat())

        return results

    async def get_active_developer_count(self, minutes: int = 30) -> int:
        """Get count of active developers.

        Args:
            minutes: Look back period

        Returns:
            Number of active developers
        """
        cutoff = datetime.now() - timedelta(minutes=minutes)

        results = await self.query("""
            MATCH (d:Developer)-[:COMMITTED]->(c:Commit)
            WHERE c.timestamp >= $cutoff
            RETURN count(DISTINCT d) as count
        """, cutoff=cutoff.isoformat())

        return results[0].get("count", 0) if results else 0

    async def get_urgent_tickets(self) -> list[dict[str, Any]]:
        """Get tickets marked as urgent or in progress.

        Returns:
            List of urgent tickets
        """
        results = await self.query("""
            MATCH (i:Issue)
            WHERE i.state IN ['IN_PROGRESS', 'REVIEW']
              AND (i.priority = 'urgent' OR 'urgent' IN i.labels)
            RETURN i.id as id, i.title as title, i.state as state, i.priority as priority
            LIMIT 10
        """)

        return results

    # ==========================================================================
    # Instance Management Queries
    # ==========================================================================

    async def register_instance(
        self,
        instance_id: str,
        name: str,
        env: str,
        team: Optional[str] = None,
    ) -> dict:
        """Register an EC2 instance in the graph."""
        result = await self.query("""
            MERGE (i:EC2Instance {id: $instance_id})
            SET i.name = $name, i.env = $env,
                i.team = $team, i.opsmate_managed = true
            RETURN i.id as id, i.name as name, i.env as env
        """,
            instance_id=instance_id,
            name=name,
            env=env,
            team=team,
        )

        logger.info(f"Registered EC2 instance: {instance_id}")
        return result[0] if result else {}

    async def get_managed_instances(self, env: Optional[str] = None) -> list[dict[str, Any]]:
        """Get OpsMate-managed instances.

        Args:
            env: Optional environment filter (staging/production)

        Returns:
            List of managed instances
        """
        if env:
            results = await self.query("""
                MATCH (i:EC2Instance)
                WHERE i.opsmate_managed = true AND i.env = $env
                RETURN i.id as id, i.name as name, i.env as env,
                       i.team as team, i.state as state
            """, env=env)
        else:
            results = await self.query("""
                MATCH (i:EC2Instance)
                WHERE i.opsmate_managed = true
                RETURN i.id as id, i.name as name, i.env as env,
                       i.team as team, i.state as state
            """)

        return results

    async def update_instance_state(self, instance_id: str, state: str) -> dict:
        """Update instance state in graph."""
        result = await self.query("""
            MATCH (i:EC2Instance {id: $instance_id})
            SET i.state = $state, i.last_updated = timestamp()
            RETURN i.id as id, i.state as state
        """, instance_id=instance_id, state=state)

        logger.info(f"Updated instance {instance_id} state to {state}")
        return result[0] if result else {}

    async def link_instance_to_repo(
        self,
        instance_id: str,
        repo_name: str,
    ) -> dict:
        """Link an EC2 instance to a repo (deployed from)."""
        result = await self.query("""
            MATCH (i:EC2Instance {id: $instance_id})
            MERGE (r:Repo {name: $repo_name})
            MERGE (r)-[:DEPLOYED_ON]->(i)
            RETURN i.id as instance, r.name as repo
        """, instance_id=instance_id, repo_name=repo_name)

        return result[0] if result else {}

    # ==========================================================================
    # Hunter Queries (Zombie Resources)
    # ==========================================================================

    async def record_zombie_volume(
        self,
        volume_id: str,
        size_gb: int,
        cost_monthly: float,
        age_days: int,
    ) -> dict:
        """Record a zombie EBS volume."""
        result = await self.query("""
            MERGE (v:EBSVolume {id: $volume_id})
            SET v.size_gb = $size_gb,
                v.cost_monthly = $cost_monthly,
                v.age_days = $age_days,
                v.is_zombie = true,
                v.recorded_at = timestamp()
            RETURN v.id as id, v.cost_monthly as cost, v.age_days as age
        """,
            volume_id=volume_id,
            size_gb=size_gb,
            cost_monthly=cost_monthly,
            age_days=age_days,
        )

        return result[0] if result else {}

    async def get_zombie_volumes(self) -> list[dict[str, Any]]:
        """Get all recorded zombie volumes."""
        results = await self.query("""
            MATCH (v:EBSVolume)
            WHERE v.is_zombie = true
            RETURN v.id as id, v.size_gb as size,
                   v.cost_monthly as cost, v.age_days as age
            ORDER BY v.cost_monthly DESC
        """)

        return results

    async def clear_zombies(self) -> int:
        """Clear all zombie records (after cleanup)."""
        results = await self.query("""
            MATCH (v:EBSVolume)
            WHERE v.is_zombie = true
            DETACH DELETE v
            RETURN count(*) as deleted
        """)

        return results[0].get("deleted", 0) if results else 0

    # ==========================================================================
    # Guard Queries (Access Monitoring)
    # ==========================================================================

    async def register_iam_user(
        self,
        user_id: str,
        username: str,
        email: Optional[str] = None,
    ) -> dict:
        """Register an IAM user in the graph."""
        result = await self.query("""
            MERGE (u:IAMUser {id: $user_id})
            SET u.username = $username, u.email = $email
            RETURN u.id as id, u.username as username, u.email as email
        """, user_id=user_id, username=username, email=email)

        return result[0] if result else {}

    async def update_user_last_active(self, user_id: str) -> dict:
        """Update user's last active timestamp."""
        result = await self.query("""
            MATCH (u:IAMUser {id: $user_id})
            SET u.last_active = timestamp()
            RETURN u.id as id, u.username as username
        """, user_id=user_id)

        return result[0] if result else {}

    async def get_stale_users(self, days: int = 30) -> list[dict[str, Any]]:
        """Get IAM users who haven't been active recently.

        Args:
            days: Inactivity threshold

        Returns:
            List of stale users
        """
        from datetime import datetime, timedelta

        cutoff = datetime.now() - timedelta(days=days)

        results = await self.query("""
            MATCH (u:IAMUser)
            WHERE u.last_active IS NULL
               OR u.last_active < $cutoff
            RETURN u.id as id, u.username as username,
                   u.email as email, u.last_active as last_active
        """, cutoff=cutoff.isoformat())

        return results

    # ==========================================================================
    # Cost Tracking Queries
    # ==========================================================================

    async def record_cost_snapshot(
        self,
        service: str,
        cost: float,
        period_start: datetime,
    ) -> dict:
        """Record a cost snapshot for tracking."""
        result = await self.query("""
            MERGE (s:CostSnapshot {service: $service, period: $period})
            SET s.cost = $cost, s.recorded_at = timestamp()
            RETURN s.service as service, s.cost as cost
        """,
            service=service,
            period=period_start.isoformat(),
            cost=cost,
        )

        return result[0] if result else {}

    async def get_cost_trend(self, days: int = 30) -> list[dict[str, Any]]:
        """Get cost trend over time.

        Args:
            days: Look back period

        Returns:
            List of cost snapshots
        """
        from datetime import datetime, timedelta

        cutoff = datetime.now() - timedelta(days=days)

        results = await self.query("""
            MATCH (s:CostSnapshot)
            WHERE s.recorded_at >= $cutoff
            RETURN s.service as service, s.cost as cost,
                   s.recorded_at as recorded_at
            ORDER BY s.recorded_at DESC
        """, cutoff=cutoff.isoformat())

        return results

    # ==========================================================================
    # Graph Setup and Maintenance
    # ==========================================================================

    async def ensure_constraints(self) -> None:
        """Create Neo4j constraints for data integrity."""
        constraints = [
            "CREATE CONSTRAINT IF NOT EXISTS FOR (i:Issue) REQUIRE i.id IS UNIQUE",
            "CREATE CONSTRAINT IF NOT EXISTS FOR (p:PR) REQUIRE p.id IS UNIQUE",
            "CREATE CONSTRAINT IF NOT EXISTS FOR (e:EC2Instance) REQUIRE e.id IS UNIQUE",
            "CREATE CONSTRAINT IF NOT EXISTS FOR (v:EBSVolume) REQUIRE v.id IS UNIQUE",
            "CREATE CONSTRAINT IF NOT EXISTS FOR (u:IAMUser) REQUIRE u.id IS UNIQUE",
            "CREATE CONSTRAINT IF NOT EXISTS FOR (d:Developer) REQUIRE d.id IS UNIQUE",
            "CREATE CONSTRAINT IF NOT EXISTS FOR (r:Repo) REQUIRE r.name IS UNIQUE",
        ]

        for cypher in constraints:
            try:
                await self.query(cypher)
            except Exception as e:
                logger.warning(f"Constraint creation skipped: {e}")

        logger.info("Neo4j constraints ensured for OpsMate")

    async def health_check(self) -> bool:
        """Check Neo4j connectivity."""
        try:
            result = await self.query("RETURN 1 as health")
            return result[0]["health"] == 1 if result else False
        except Exception as e:
            logger.error(f"Neo4j health check failed: {e}")
            return False

    async def __aenter__(self) -> "GraphService":
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.close()


# Convenience function for getting GraphService
def get_graph_service() -> GraphService:
    """Get GraphService instance with default connection."""
    return GraphService()


# Test function (run directly to verify connection)
async def _test_connection():
    """Quick test to verify Neo4j connection."""
    print("Testing Neo4j connection for OpsMate...")

    graph = GraphService()

    # Health check
    healthy = await graph.health_check()
    print(f"Health check: {'✓' if healthy else '✗'}")

    if healthy:
        # Ensure constraints
        await graph.ensure_constraints()
        print("Constraints created: ✓")

        # Test Watchman queries
        active = await graph.get_active_developer_count(minutes=30)
        print(f"Active developers: {active}")

        # Test Instance registration
        result = await graph.register_instance(
            instance_id="i-test123",
            name="test-staging",
            env="staging",
            team="dev",
        )
        print(f"Instance registered: {result}")

    await graph.close()
    print("Connection test complete.")


if __name__ == "__main__":
    import asyncio
    asyncio.run(_test_connection())
