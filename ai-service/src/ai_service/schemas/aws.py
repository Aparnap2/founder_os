"""AWS Schemas for OpsMate.

Pydantic models for AWS resources and operations.
"""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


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


# =============================================================================
# EC2 Models
# =============================================================================

class EC2InstanceBase(BaseModel):
    """Base EC2 instance model."""
    id: str = Field(..., description="Instance ID (i-xxxxxxxx)")
    name: str = Field(..., description="Name tag or ID")
    instance_type: str = Field(..., description="Instance type (t3.micro, etc.)")
    state: EC2State = Field(..., description="Current instance state")


class EC2InstanceCreate(EC2InstanceBase):
    """Model for creating EC2 instance config."""
    tag_env: Optional[str] = Field(None, description="Environment tag (staging/production)")
    tag_team: Optional[str] = Field(None, description="Team/owner tag")
    tag_opsmate_managed: bool = Field(False, description="Managed by OpsMate")


class EC2InstanceResponse(EC2InstanceBase):
    """Response model for EC2 instance."""
    tag_env: Optional[str] = None
    tag_team: Optional[str] = None
    tag_opsmate_managed: bool = False
    private_ip: Optional[str] = None
    public_ip: Optional[str] = None
    launch_time: Optional[datetime] = None


class EC2OperationRequest(BaseModel):
    """Request model for EC2 operations."""
    instance_ids: list[str] = Field(..., min_length=1, description="Instance IDs")
    force: bool = Field(False, description="Force stop (like power button)")
    dry_run: bool = Field(False, description="Test without actual action")


class EC2OperationResponse(BaseModel):
    """Response model for EC2 operations."""
    action: str = Field(..., description="Action performed (start/stop)")
    instance_ids: list[str] = Field(..., description="Affected instance IDs")
    previous_state: Optional[str] = None
    current_state: Optional[str] = None
    dry_run: bool = False


# =============================================================================
# EBS Models
# =============================================================================

class EBSVolumeBase(BaseModel):
    """Base EBS volume model."""
    id: str = Field(..., description="Volume ID (vol-xxxxxxxx)")
    size_gb: int = Field(..., ge=1, description="Volume size in GB")
    volume_type: str = Field(..., description="Volume type (gp2, gp3, io1, etc.)")
    state: VolumeState = Field(..., description="Current volume state")


class EBSVolumeResponse(EBSVolumeBase):
    """Response model for EBS volume."""
    attached_instance_id: Optional[str] = None
    create_time: Optional[datetime] = None
    cost_monthly: float = Field(0.0, description="Estimated monthly cost")
    is_zombie: bool = Field(False, description="True if unattached")


class ZombieVolumeResponse(EBSVolumeResponse):
    """Response model for zombie volume."""
    savings: float = Field(..., description="Monthly savings if deleted")
    age_days: Optional[int] = Field(None, description="Days since creation")


class VolumeDeleteRequest(BaseModel):
    """Request model for deleting volumes."""
    volume_ids: list[str] = Field(..., min_length=1, description="Volume IDs to delete")
    dry_run: bool = Field(False, description="Test without actual action")


class VolumeDeleteResponse(BaseModel):
    """Response model for volume deletion."""
    deleted: list[str] = Field(default_factory=list, description="Deleted volume IDs")
    failed: dict[str, str] = Field(default_factory=dict, description="Failed deletions")


# =============================================================================
# Snapshot Models
# =============================================================================

class SnapshotResponse(BaseModel):
    """Response model for EBS snapshot."""
    id: str = Field(..., description="Snapshot ID (snap-xxxxxxxx)")
    size_gb: int = Field(..., description="Snapshot size in GB")
    cost_monthly: float = Field(..., description="Monthly storage cost")
    age_days: int = Field(..., description="Age in days")
    description: Optional[str] = None


class OldSnapshotResponse(BaseModel):
    """Response model for old snapshots."""
    snapshots: list[SnapshotResponse] = Field(default_factory=list)
    total_monthly_cost: float = 0.0
    potential_savings: float = 0.0


# =============================================================================
# IAM Models
# =============================================================================

class IAMUserBase(BaseModel):
    """Base IAM user model."""
    id: str = Field(..., description="IAM user ID")
    name: str = Field(..., description="IAM username")


class IAMUserResponse(IAMUserBase):
    """Response model for IAM user."""
    email: Optional[str] = None
    access_keys: list[str] = Field(default_factory=list)
    groups: list[str] = Field(default_factory=list)
    last_active: Optional[datetime] = None
    user_created: Optional[datetime] = None


class DepartedUserResponse(IAMUserResponse):
    """Response model for departed user."""
    slack_missing: bool = Field(False, description="Not in Slack workspace")
    github_missing: bool = Field(False, description="Not in GitHub org")
    access_revoke_suggested: bool = Field(False)


class AccessRevokeRequest(BaseModel):
    """Request model for revoking access."""
    username: str = Field(..., description="IAM username to revoke")
    revoke_access_keys: bool = Field(True, description="Delete access keys")
    remove_from_groups: bool = Field(True, description="Remove from IAM groups")
    dry_run: bool = Field(False, description="Test without actual action")


class AccessRevokeResponse(BaseModel):
    """Response model for access revocation."""
    username: str
    removed_from_groups: list[str] = Field(default_factory=list)
    deleted_access_keys: list[str] = Field(default_factory=list)
    dry_run: bool = False


# =============================================================================
# Cost Models
# =============================================================================

class MonthlyCostBreakdown(BaseModel):
    """Monthly cost breakdown by service."""
    ec2_running: float = 0.0
    ebs_volumes: float = 0.0
    ebs_snapshots: float = 0.0
    total: float = 0.0


class CostSavingsReport(BaseModel):
    """Cost savings report from Watchman/Hunter."""
    ec2_savings: float = Field(0.0, description="Savings from stopped instances")
    zombie_savings: float = Field(0.0, description="Savings from deleted volumes")
    snapshot_savings: float = Field(0.0, description="Savings from old snapshots")
    total_savings: float = 0.0
    period: str = Field("monthly", description="Reporting period")


# =============================================================================
# Config Models
# =============================================================================

class AWSConfig(BaseModel):
    """AWS configuration for OpsMate."""
    aws_access_key_id: Optional[str] = None
    aws_secret_access_key: Optional[str] = None
    aws_region: str = Field("us-east-1", description="AWS region")
    tag_env: str = Field("staging", description="Tag key for environment")
    default_shutdown_time: str = Field("20:00", description="Default shutdown time (HH:MM)")
    timezone: str = Field("America/New_York", description="Timezone for schedule")


class AWSConfigUpdate(BaseModel):
    """Update request for AWS config."""
    aws_access_key_id: Optional[str] = None
    aws_secret_access_key: Optional[str] = None
    aws_region: Optional[str] = None
    tag_env: Optional[str] = None
    default_shutdown_time: Optional[str] = None
    timezone: Optional[str] = None
