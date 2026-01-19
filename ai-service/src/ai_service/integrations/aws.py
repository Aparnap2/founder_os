"""AWS Integration for OpsMate.

Provides Boto3 wrappers for EC2, EBS, IAM operations.
Supports both real AWS and mock testing with moto.
"""

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional, AsyncGenerator

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)


class EC2State(str, Enum):
    """EC2 instance states."""
    PENDING = "pending"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    TERMINATED = "terminated"


class VolumeState(str, Enum):
    """EBS volume states."""
    CREATING = "creating"
    AVAILABLE = "available"
    IN_USE = "in-use"
    DELETING = "deleting"
    DELETED = "deleted"
    ERROR = "error"


@dataclass
class EC2Instance:
    """Represents an EC2 instance."""
    id: str
    name: str
    instance_type: str
    state: EC2State
    tag_env: Optional[str] = None
    tag_team: Optional[str] = None
    tag_opsmate_managed: bool = False
    private_ip: Optional[str] = None
    public_ip: Optional[str] = None
    launch_time: Optional[datetime] = None

    @classmethod
    def from_boto3(cls, instance: dict) -> "EC2Instance":
        """Create EC2Instance from boto3 describe_instances response."""
        tags = {t["Key"]: t["Value"] for t in instance.get("Tags", [])}
        return cls(
            id=instance["InstanceId"],
            name=tags.get("Name", instance["InstanceId"]),
            instance_type=instance["InstanceType"],
            state=EC2State(instance["State"]["Name"]),
            tag_env=tags.get("Environment") or tags.get("env"),
            tag_team=tags.get("Team") or tags.get("team"),
            tag_opsmate_managed=tags.get("OpsMate") == "true",
            private_ip=instance.get("PrivateIpAddress"),
            public_ip=instance.get("PublicIpAddress"),
            launch_time=instance.get("LaunchTime"),
        )


@dataclass
class EBSVolume:
    """Represents an EBS volume."""
    id: str
    size_gb: int
    volume_type: str  # gp2, gp3, io1, io2, st1, sc1
    state: VolumeState
    attached_instance_id: Optional[str] = None
    create_time: Optional[datetime] = None
    cost_monthly: float = 0.0

    @property
    def is_zombie(self) -> bool:
        """Volume is a zombie if not attached to any instance."""
        return self.state == VolumeState.AVAILABLE

    @classmethod
    def from_boto3(cls, volume: dict) -> "EBSVolume":
        """Create EBSVolume from boto3 describe_volumes response."""
        attachments = volume.get("Attachments", [])
        attached_instance = attachments[0]["InstanceId"] if attachments else None

        # Calculate approximate monthly cost ($0.08/GB for gp2)
        size = volume["Size"]
        volume_type = volume["VolumeType"]
        rates = {"gp2": 0.08, "gp3": 0.08, "io1": 0.125, "io2": 0.125, "st1": 0.045, "sc1": 0.025}
        cost = size * rates.get(volume_type, 0.08)

        return cls(
            id=volume["VolumeId"],
            size_gb=size,
            volume_type=volume_type,
            state=VolumeState(volume["State"]),
            attached_instance_id=attached_instance,
            create_time=volume.get("CreateTime"),
            cost_monthly=cost,
        )


@dataclass
class IAMUser:
    """Represents an IAM user."""
    id: str
    name: str
    email: Optional[str] = None
    access_keys: list[str] = field(default_factory=list)
    groups: list[str] = field(default_factory=list)
    last_active: Optional[datetime] = None
    user_created: Optional[datetime] = None

    @classmethod
    def from_boto3(cls, user: dict, groups: list[str] = None) -> "IAMUser":
        """Create IAMUser from boto3 iam response."""
        return cls(
            id=user["UserId"],
            name=user["UserName"],
            email=user.get("UserDetailList", [{}])[0].get("Email", ""),
            access_keys=[k["AccessKeyId"] for k in user.get("AccessKeys", [])],
            groups=groups or [],
            last_active=user.get("PasswordLastUsed"),
            user_created=user.get("CreateDate"),
        )


@dataclass
class ZombieResource:
    """Represents a zombie AWS resource (volume or snapshot)."""
    resource_type: str  # 'volume' or 'snapshot'
    id: str
    size_gb: int
    cost_monthly: float
    age_days: int
    region: str


class AWSClient:
    """Boto3 wrapper for OpsMate AWS operations.

    Supports both real AWS and mock testing.
    """

    def __init__(
        self,
        aws_access_key_id: Optional[str] = None,
        aws_secret_access_key: Optional[str] = None,
        aws_region: str = "us-east-1",
        mock: bool = False,
    ):
        """Initialize AWS client.

        Args:
            aws_access_key_id: AWS access key (from env if None)
            aws_secret_access_key: AWS secret key (from env if None)
            aws_region: AWS region
            mock: Use moto for mocking (testing)
        """
        self.aws_region = aws_region
        self.mock = mock

        if mock:
            self._setup_mock()
        else:
            self.ec2 = boto3.client(
                "ec2",
                region_name=aws_region,
                aws_access_key_id=aws_access_key_id,
                aws_secret_access_key=aws_secret_access_key,
            )
            self.iam = boto3.client(
                "iam",
                aws_access_key_id=aws_access_key_id,
                aws_secret_access_key=aws_secret_access_key,
            )

    def _setup_mock(self):
        """Setup moto mock for testing.

        Raises:
            RuntimeError: If moto is not installed when mock=True
        """
        try:
            import moto

            self._mock_ec2 = moto.mock_aws()
            self._mock_ec2.start()
            self.ec2 = boto3.client("ec2", region_name=self.aws_region)
            self.iam = boto3.client("iam")
            logger.info("Using moto mock for AWS")
        except ImportError as e:
            logger.error(f"moto not installed: {e}")
            raise RuntimeError(
                "moto is required for mock=True mode. "
                "Install it with: pip install moto"
            ) from e

    def close(self):
        """Clean up mock resources."""
        if self.mock and hasattr(self, "_mock_ec2"):
            self._mock_ec2.stop()

    # =========================================================================
    # EC2 Operations
    # =========================================================================

    async def get_instances_by_tag(
        self,
        tag_key: str,
        tag_value: str,
        state_filter: Optional[list[str]] = None,
    ) -> list[EC2Instance]:
        """Get EC2 instances by tag.

        Args:
            tag_key: Tag key (e.g., 'Environment' or 'env')
            tag_value: Tag value (e.g., 'staging' or 'production')
            state_filter: Filter by instance state

        Returns:
            List of matching EC2 instances
        """
        filters = [
            {"Name": f"tag:{tag_key}", "Values": [tag_value]},
        ]
        if state_filter:
            filters.append({"Name": "instance-state-name", "Values": state_filter})

        try:
            response = await asyncio.to_thread(
                self.ec2.describe_instances,
                Filters=filters,
            )
            instances = []

            for reservation in response["Reservations"]:
                for inst in reservation["Instances"]:
                    instances.append(EC2Instance.from_boto3(inst))

            logger.info(f"Found {len(instances)} instances with {tag_key}={tag_value}")
            return instances

        except ClientError as e:
            logger.error(f"Failed to describe instances: {e}")
            raise

    async def get_staging_instances(self) -> list[EC2Instance]:
        """Get all staging instances (env=staging)."""
        return await self.get_instances_by_tag("env", "staging")

    async def get_production_instances(self) -> list[EC2Instance]:
        """Get all production instances (env=production)."""
        return await self.get_instances_by_tag("env", "production")

    async def stop_instances(
        self,
        instance_ids: list[str],
        force: bool = False,
        dry_run: bool = False,
    ) -> dict:
        """Stop EC2 instances.

        Args:
            instance_ids: List of instance IDs to stop
            force: Force stop (like power button)
            dry_run: Test without actual action

        Returns:
            Stop operation response
        """
        try:
            if dry_run:
                # Verify permissions - DryRunOperation error is expected
                await asyncio.to_thread(
                    self.ec2.stop_instances,
                    InstanceIds=instance_ids,
                    DryRun=True,
                )
                return {"dry_run": True, "message": "Permission check passed"}

            response = await asyncio.to_thread(
                self.ec2.stop_instances,
                InstanceIds=instance_ids,
                Force=force,
                DryRun=False,
            )

            stopped = [i["InstanceId"] for i in response["StoppingInstances"]]
            logger.info(f"Stopped instances: {stopped}")

            return {
                "stopped": stopped,
                "previous_state": response["StoppingInstances"][0]["PreviousState"]["Name"],
                "current_state": response["StoppingInstances"][0]["CurrentState"]["Name"],
            }

        except ClientError as e:
            # Handle DryRunOperation - this means permission check passed
            if "DryRunOperation" in str(e):
                return {"dry_run": True, "message": "Permission check passed"}
            logger.error(f"Failed to stop instances: {e}")
            raise

    async def start_instances(
        self,
        instance_ids: list[str],
        dry_run: bool = False,
    ) -> dict:
        """Start EC2 instances.

        Args:
            instance_ids: List of instance IDs to start
            dry_run: Test without actual action

        Returns:
            Start operation response
        """
        try:
            if dry_run:
                await asyncio.to_thread(
                    self.ec2.start_instances,
                    InstanceIds=instance_ids,
                    DryRun=True,
                )
                return {"dry_run": True, "message": "Permission check passed"}

            response = await asyncio.to_thread(
                self.ec2.start_instances,
                InstanceIds=instance_ids,
                DryRun=False,
            )

            started = [i["InstanceId"] for i in response["StartingInstances"]]
            logger.info(f"Started instances: {started}")

            return {
                "started": started,
                "previous_state": response["StartingInstances"][0]["PreviousState"]["Name"],
                "current_state": response["StartingInstances"][0]["CurrentState"]["Name"],
            }

        except ClientError as e:
            logger.error(f"Failed to start instances: {e}")
            raise

    # =========================================================================
    # EBS Operations
    # =========================================================================

    async def get_zombie_volumes(self) -> list[EBSVolume]:
        """Get unattached (zombie) EBS volumes.

        Returns:
            List of unattached volumes with cost estimates
        """
        try:
            response = await asyncio.to_thread(
                self.ec2.describe_volumes,
                Filters=[{"Name": "status", "Values": ["available"]}]
            )

            volumes = [
                EBSVolume.from_boto3(vol)
                for vol in response["Volumes"]
            ]

            logger.info(f"Found {len(volumes)} zombie volumes")
            return volumes

        except ClientError as e:
            logger.error(f"Failed to describe volumes: {e}")
            raise

    async def get_all_volumes(self) -> list[EBSVolume]:
        """Get all EBS volumes.

        Returns:
            List of all volumes
        """
        try:
            response = await asyncio.to_thread(self.ec2.describe_volumes)
            return [
                EBSVolume.from_boto3(vol)
                for vol in response["Volumes"]
            ]
        except ClientError as e:
            logger.error(f"Failed to describe volumes: {e}")
            raise

    async def delete_volume(
        self,
        volume_id: str,
        dry_run: bool = False,
    ) -> dict:
        """Delete an EBS volume.

        Args:
            volume_id: Volume ID to delete
            dry_run: Test without actual action

        Returns:
            Delete operation response
        """
        try:
            if dry_run:
                await asyncio.to_thread(
                    self.ec2.delete_volume,
                    VolumeId=volume_id,
                    DryRun=True,
                )
                return {"dry_run": True, "message": "Permission check passed"}

            await asyncio.to_thread(
                self.ec2.delete_volume,
                VolumeId=volume_id,
                DryRun=False,
            )
            logger.info(f"Deleted volume: {volume_id}")

            return {"deleted": volume_id}

        except ClientError as e:
            # Handle DryRunOperation - this means permission check passed
            if "DryRunOperation" in str(e):
                return {"dry_run": True, "message": "Permission check passed"}
            logger.error(f"Failed to delete volume {volume_id}: {e}")
            raise

    async def get_old_snapshots(
        self,
        days_old: int = 30,
    ) -> list[dict]:
        """Get snapshots older than specified days.

        Args:
            days_old: Minimum age in days

        Returns:
            List of old snapshots with details
        """
        try:
            from datetime import timedelta, timezone

            cutoff = datetime.now(timezone.utc) - timedelta(days=days_old)

            response = await asyncio.to_thread(
                self.ec2.describe_snapshots,
                OwnerIds=["self"],
            )
            old_snapshots = []

            for snap in response["Snapshots"]:
                # AWS returns timezone-aware datetime, ensure comparison works
                snap_time = snap["StartTime"]
                if snap_time.tzinfo is None:
                    snap_time = snap_time.replace(tzinfo=timezone.utc)
                if snap_time < cutoff:
                    age = datetime.now(timezone.utc) - snap_time
                    old_snapshots.append({
                        "id": snap["SnapshotId"],
                        "size_gb": snap["VolumeSize"],
                        "cost_monthly": snap["VolumeSize"] * 0.05,  # ~$0.05/GB
                        "age_days": age.days,
                        "description": snap.get("Description", ""),
                    })

            logger.info(f"Found {len(old_snapshots)} snapshots older than {days_old} days")
            return old_snapshots

        except ClientError as e:
            logger.error(f"Failed to describe snapshots: {e}")
            raise

    # =========================================================================
    # IAM Operations
    # =========================================================================

    async def list_iam_users(self) -> list[IAMUser]:
        """List all IAM users.

        Returns:
            List of IAM users
        """
        try:
            response = await asyncio.to_thread(self.iam.list_users)
            users = []

            for user in response["Users"]:
                # Get user groups
                groups_response = await asyncio.to_thread(
                    self.iam.list_groups_for_user,
                    UserName=user["UserName"],
                )
                groups = [g["GroupName"] for g in groups_response["Groups"]]

                users.append(IAMUser.from_boto3(user, groups))

            logger.info(f"Found {len(users)} IAM users")
            return users

        except ClientError as e:
            logger.error(f"Failed to list users: {e}")
            raise

    async def get_user_access_keys(self, username: str) -> list[str]:
        """Get access key IDs for a user.

        Args:
            username: IAM username

        Returns:
            List of access key IDs
        """
        try:
            response = await asyncio.to_thread(
                self.iam.list_access_keys,
                UserName=username,
            )
            return [k["AccessKeyId"] for k in response["AccessKeyMetadata"]]
        except ClientError as e:
            logger.error(f"Failed to list access keys for {username}: {e}")
            raise

    async def delete_access_key(
        self,
        username: str,
        access_key_id: str,
    ) -> dict:
        """Delete an access key.

        Args:
            username: IAM username
            access_key_id: Access key ID to delete

        Returns:
            Delete operation result
        """
        try:
            await asyncio.to_thread(
                self.iam.delete_access_key,
                UserName=username,
                AccessKeyId=access_key_id,
            )
            logger.info(f"Deleted access key {access_key_id} for {username}")
            return {"deleted": access_key_id, "username": username}
        except ClientError as e:
            logger.error(f"Failed to delete access key: {e}")
            raise

    async def remove_user_from_groups(self, username: str) -> list[str]:
        """Remove user from all IAM groups.

        Args:
            username: IAM username

        Returns:
            List of groups user was removed from
        """
        try:
            removed_from = []

            groups_response = await asyncio.to_thread(
                self.iam.list_groups_for_user,
                UserName=username,
            )
            for group in groups_response["Groups"]:
                await asyncio.to_thread(
                    self.iam.remove_user_from_group,
                    GroupName=group["GroupName"],
                    UserName=username,
                )
                removed_from.append(group["GroupName"])

            if removed_from:
                logger.info(f"Removed {username} from groups: {removed_from}")

            return removed_from

        except ClientError as e:
            logger.error(f"Failed to remove user from groups: {e}")
            raise

    # =========================================================================
    # Cost Estimation
    # =========================================================================

    async def estimate_monthly_cost(self) -> dict:
        """Estimate monthly AWS costs for managed resources.

        Returns:
            Cost breakdown by service
        """
        costs = {
            "ec2_running": 0.0,
            "ebs_volumes": 0.0,
            "ebs_snapshots": 0.0,
            "total": 0.0,
        }

        # EC2 running costs (rough estimate)
        running = await self.get_instances_by_tag("env", "staging", ["running"])
        for inst in running:
            rates = {"t3.micro": 0.0104, "t3.small": 0.0208, "t3.medium": 0.0416}
            hourly = rates.get(inst.instance_type, 0.05)
            costs["ec2_running"] += hourly * 24 * 30  # Monthly

        # EBS volumes
        volumes = await self.get_all_volumes()
        costs["ebs_volumes"] = sum(v.cost_monthly for v in volumes)

        # Snapshots
        snapshots = await self.get_old_snapshots(days_old=1)
        costs["ebs_snapshots"] = sum(s["cost_monthly"] for s in snapshots)

        costs["total"] = costs["ec2_running"] + costs["ebs_volumes"] + costs["ebs_snapshots"]

        return costs


# =============================================================================
# Factory Function
# =============================================================================

def get_aws_client(
    use_mock: bool = False,
    aws_access_key_id: Optional[str] = None,
    aws_secret_access_key: Optional[str] = None,
    aws_region: str = "us-east-1",
) -> AWSClient:
    """Factory function to create AWS client.

    Args:
        use_mock: Use moto mock for testing
        aws_access_key_id: AWS access key (from env if None)
        aws_secret_access_key: AWS secret key (from env if None)
        aws_region: AWS region

    Returns:
        Configured AWSClient instance
    """
    return AWSClient(
        aws_access_key_id=aws_access_key_id,
        aws_secret_access_key=aws_secret_access_key,
        aws_region=aws_region,
        mock=use_mock,
    )
