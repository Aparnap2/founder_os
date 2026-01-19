"""Lemon Squeezy Payment Integration for OpsMate.

Handles subscription webhooks, customer management, and usage tracking.
"""

import hashlib
import hmac
import logging
from datetime import datetime
from enum import Enum
from typing import Optional
from urllib.parse import quote_plus

import httpx
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class SubscriptionStatus(str, Enum):
    """Subscription statuses from Lemon Squeezy."""
    ACTIVE = "active"
    PAST_DUE = "past_due"
    CANCELLED = "cancelled"
    UNPAID = "unpaid"
    TRIALING = "trialing"


class PlanTier(str, Enum):
    """OpsMate plan tiers."""
    STARTER = "starter"
    PRO = "pro"
    ENTERPRISE = "enterprise"


# =============================================================================
# API Models
# =============================================================================

class LemonSqueezyConfig(BaseModel):
    """Configuration for Lemon Squeezy integration."""
    api_key: str = Field(..., description="Lemon Squeezy API key")
    webhook_secret: str = Field(..., description="Webhook signing secret")
    base_url: str = "https://api.lemonsqueezy.com/v1"
    variant_ids: dict[str, str] = Field(
        default_factory=lambda: {
            "starter": "12345",
            "pro": "67890",
            "enterprise": "11111",
        },
        description="Product variant IDs per plan",
    )


class Customer(BaseModel):
    """Customer information from Lemon Squeezy."""
    id: str
    email: str
    name: str
    status: str
    created_at: datetime


class Subscription(BaseModel):
    """Subscription information from Lemon Squeezy."""
    id: str
    customer_id: str
    status: SubscriptionStatus
    plan_tier: PlanTier
    current_period_start: datetime
    current_period_end: datetime
    cancel_at_period_end: bool
    created_at: datetime


class UsageRecord(BaseModel):
    """Usage record for metered billing."""
    id: str
    subscription_id: str
    action_type: str  # 'watchman_run', 'hunter_scan', 'guard_scan'
    quantity: int
    timestamp: datetime


# =============================================================================
# Client
# =============================================================================

class LemonSqueezyClient:
    """Client for Lemon Squeezy API operations.

    Handles:
    - Subscription management
    - Customer lookup
    - Webhook verification
    - Usage tracking
    """

    def __init__(self, config: LemonSqueezyConfig):
        """Initialize the client.

        Args:
            config: Lemon Squeezy configuration
        """
        self.config = config
        self.headers = {
            "Authorization": f"Bearer {config.api_key}",
            "Accept": "application/vnd.api+json",
            "Content-Type": "application/vnd.api+json",
        }

    async def _request(
        self,
        method: str,
        endpoint: str,
        data: Optional[dict] = None,
    ) -> dict:
        """Make an API request.

        Args:
            method: HTTP method
            endpoint: API endpoint
            data: Optional request body

        Returns:
            Response JSON
        """
        url = f"{self.config.base_url}{endpoint}"

        async with httpx.AsyncClient() as client:
            response = await client.request(
                method=method,
                url=url,
                headers=self.headers,
                json=data,
            )

            response.raise_for_status()
            return response.json()

    async def get_subscription(self, subscription_id: str) -> Subscription:
        """Get subscription details.

        Args:
            subscription_id: Subscription ID

        Returns:
            Subscription model
        """
        data = await self._request("GET", f"/subscriptions/{subscription_id}")
        attrs = data["data"]["attributes"]

        return Subscription(
            id=data["data"]["id"],
            customer_id=str(attrs["customer_id"]),
            status=SubscriptionStatus(attrs["status"]),
            plan_tier=self._parse_plan_tier(attrs),
            current_period_start=attrs["current_period_start"],
            current_period_end=attrs["current_period_end"],
            cancel_at_period_end=attrs["cancel_at_period_end"],
            created_at=attrs["created_at"],
        )

    async def get_customer_subscriptions(self, customer_email: str) -> list[Subscription]:
        """Get all subscriptions for a customer.

        Args:
            customer_email: Customer email

        Returns:
            List of subscriptions
        """
        # URL-encode customer_email to prevent injection and handle special chars
        encoded_email = quote_plus(customer_email)
        data = await self._request(
            "GET",
            f"/subscriptions?filter[customer_email]={encoded_email}",
        )

        subscriptions = []
        for item in data.get("data", []):
            attrs = item["attributes"]
            subscriptions.append(Subscription(
                id=item["id"],
                customer_id=str(attrs["customer_id"]),
                status=SubscriptionStatus(attrs["status"]),
                plan_tier=self._parse_plan_tier(attrs),
                current_period_start=attrs["current_period_start"],
                current_period_end=attrs["current_period_end"],
                cancel_at_period_end=attrs["cancel_at_period_end"],
                created_at=attrs["created_at"],
            ))

        return subscriptions

    async def cancel_subscription(self, subscription_id: str) -> Subscription:
        """Cancel a subscription.

        Args:
            subscription_id: Subscription ID

        Returns:
            Updated subscription
        """
        await self._request(
            "POST",
            f"/subscriptions/{subscription_id}/cancel",
        )

        return await self.get_subscription(subscription_id)

    def verify_webhook_signature(
        self,
        payload: bytes,
        signature: str,
    ) -> bool:
        """Verify webhook signature.

        Args:
            payload: Raw request body
            signature: X-Signature header value

        Returns:
            True if signature is valid
        """
        expected = hmac.new(
            self.config.webhook_secret.encode(),
            payload,
            hashlib.sha256,
        ).hexdigest()

        return hmac.compare_digest(signature, expected)

    def _parse_plan_tier(self, attrs: dict) -> PlanTier:
        """Parse plan tier from subscription attributes."""
        # This depends on how you set up variants in Lemon Squeezy
        variant_id = str(attrs.get("variant_id", ""))
        variant_map = {v: k for k, v in self.config.variant_ids.items()}

        if variant_id in variant_map:
            return PlanTier(variant_map[variant_id])

        # Fallback: check product name or variant name
        variant_name = attrs.get("variant_name", "").lower()
        for tier in PlanTier:
            if tier.value in variant_name:
                return tier

        return PlanTier.STARTER


# =============================================================================
# Webhook Handler
# =============================================================================

class WebhookEvent(BaseModel):
    """Webhook event wrapper."""
    event_name: str
    data: dict


class WebhookHandler:
    """Handle Lemon Squeezy webhooks.

    Maps events to handler functions.
    """

    def __init__(self, client: LemonSqueezyClient):
        """Initialize handler.

        Args:
            client: Lemon Squeezy client
        """
        self.client = client
        self.handlers = {
            "subscription_created": self.handle_subscription_created,
            "subscription_updated": self.handle_subscription_updated,
            "subscription_cancelled": self.handle_subscription_cancelled,
            "subscription_expired": self.handle_subscription_expired,
            "payment_failed": self.handle_payment_failed,
            "payment_succeeded": self.handle_payment_succeeded,
        }

    async def handle(self, event: WebhookEvent) -> dict:
        """Process a webhook event.

        Args:
            event: Webhook event

        Returns:
            Result of handling
        """
        handler = self.handlers.get(event.event_name)

        if not handler:
            logger.warning(f"Unknown webhook event: {event.event_name}")
            return {"status": "ignored", "event": event.event_name}

        try:
            result = await handler(event.data)
            return {"status": "processed", "event": event.event_name, "result": result}
        except Exception as e:
            logger.error(f"Webhook handler failed: {e}")
            return {"status": "error", "event": event.event_name, "error": str(e)}

    async def handle_subscription_created(self, data: dict) -> dict:
        """Handle new subscription."""
        attrs = data["attributes"]
        return {
            "subscription_id": data["id"],
            "customer_email": attrs.get("user_email"),
            "status": attrs["status"],
            "plan": attrs.get("variant_name"),
        }

    async def handle_subscription_updated(self, data: dict) -> dict:
        """Handle subscription update (e.g., plan change, renewal)."""
        return {
            "subscription_id": data["id"],
            "status": data["attributes"]["status"],
        }

    async def handle_subscription_cancelled(self, data: dict) -> dict:
        """Handle subscription cancellation."""
        logger.info(f"Subscription cancelled: {data['id']}")
        return {"subscription_id": data["id"], "status": "cancelled"}

    async def handle_subscription_expired(self, data: dict) -> dict:
        """Handle subscription expiration."""
        logger.info(f"Subscription expired: {data['id']}")
        return {"subscription_id": data["id"], "status": "expired"}

    async def handle_payment_failed(self, data: dict) -> dict:
        """Handle failed payment."""
        logger.warning(f"Payment failed for subscription: {data['id']}")
        return {
            "subscription_id": data["id"],
            "status": "payment_failed",
            "error": data["attributes"].get("status"),
        }

    async def handle_payment_succeeded(self, data: dict) -> dict:
        """Handle successful payment."""
        logger.info(f"Payment succeeded for subscription: {data['id']}")
        return {"subscription_id": data["id"], "status": "paid"}


# =============================================================================
# Usage Tracking
# =============================================================================

class UsageTracker:
    """Track usage for metered billing.

    Records actions like Watchman runs, Hunter scans, etc.
    """

    def __init__(self, client: LemonSqueezyClient):
        """Initialize tracker.

        Args:
            client: Lemon Squeezy client
        """
        self.client = client

    async def record_action(
        self,
        subscription_id: str,
        action_type: str,
        quantity: int = 1,
    ) -> UsageRecord:
        """Record a usage action.

        Args:
            subscription_id: Subscription ID
            action_type: Action type (watchman_run, hunter_scan, etc.)
            quantity: Number of actions

        Returns:
            Usage record
        """
        # In production, this would call the Lemon Squeezy API
        # For now, we log it
        logger.info(
            f"Usage recorded: sub={subscription_id}, action={action_type}, qty={quantity}"
        )

        return UsageRecord(
            id=f"usage_{datetime.utcnow().timestamp()}",
            subscription_id=subscription_id,
            action_type=action_type,
            quantity=quantity,
            timestamp=datetime.utcnow(),
        )

    async def record_watchman_run(
        self,
        subscription_id: str,
        instances_stopped: int = 0,
    ) -> UsageRecord:
        """Record a Watchman run.

        Args:
            subscription_id: Subscription ID
            instances_stopped: Number of instances stopped

        Returns:
            Usage record
        """
        return await self.record_action(
            subscription_id=subscription_id,
            action_type="watchman_run",
            quantity=1,
        )

    async def record_hunter_scan(
        self,
        subscription_id: str,
        zombies_found: int = 0,
        resources_cleaned: int = 0,
    ) -> UsageRecord:
        """Record a Hunter scan.

        Args:
            subscription_id: Subscription ID
            zombies_found: Number of zombies found
            resources_cleaned: Number of resources cleaned

        Returns:
            Usage record
        """
        return await self.record_action(
            subscription_id=subscription_id,
            action_type="hunter_scan",
            quantity=1,
        )

    async def record_guard_scan(
        self,
        subscription_id: str,
        departed_detected: int = 0,
        access_revoked: int = 0,
    ) -> UsageRecord:
        """Record a Guard scan.

        Args:
            subscription_id: Subscription ID
            departed_detected: Number of departed users detected
            access_revoked: Number of access revocations

        Returns:
            Usage record
        """
        return await self.record_action(
            subscription_id=subscription_id,
            action_type="guard_scan",
            quantity=1,
        )


# =============================================================================
# Factory
# =============================================================================

def get_lemonsqueezy_client(
    api_key: Optional[str] = None,
    webhook_secret: Optional[str] = None,
) -> LemonSqueezyClient:
    """Factory function to create Lemon Squeezy client.

    Args:
        api_key: API key (from env if None)
        webhook_secret: Webhook secret (from env if None)

    Returns:
        Configured client
    """
    import os

    config = LemonSqueezyConfig(
        api_key=api_key or os.getenv("LEMON_SQUEEZY_API_KEY", ""),
        webhook_secret=webhook_secret or os.getenv("LEMON_SQUEEZY_WEBHOOK_SECRET", ""),
    )

    return LemonSqueezyClient(config)


def get_webhook_handler(client: Optional[LemonSqueezyClient] = None) -> WebhookHandler:
    """Factory function to create webhook handler.

    Args:
        client: Optional client (created if not provided)

    Returns:
        Configured handler
    """
    if client is None:
        client = get_lemonsqueezy_client()

    return WebhookHandler(client)
