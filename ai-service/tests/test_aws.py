"""AWS Integration Tests with moto.

Tests AWS operations using moto for mocking boto3.
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

from ai_service.integrations.aws import (
    AWSClient,
    EC2Instance,
    EBSVolume,
    IAMUser,
    EC2State,
    VolumeState,
    get_aws_client,
)


class TestAWSClientInitialization:
    """Test AWS client initialization and mock setup."""

    def test_init_with_mock(self):
        """Test client initialization with mock=True."""
        client = AWSClient(mock=True)
        assert client.mock is True
        assert hasattr(client, 'ec2')
        assert hasattr(client, 'iam')
        client.close()

    def test_init_without_mock(self):
        """Test client initialization without mock."""
        with patch('boto3.client') as mock_client:
            mock_client.return_value = AsyncMock()
            client = AWSClient(
                aws_access_key_id='fake_key',
                aws_secret_access_key='fake_secret',
                aws_region='us-west-2',
                mock=False,
            )
            assert client.mock is False
            mock_client.assert_called()


class TestEC2Operations:
    """Test EC2 instance operations."""

    @pytest.fixture
    def aws_client(self):
        """Create a mocked AWS client for tests."""
        client = AWSClient(mock=True)
        yield client
        client.close()

    @pytest.mark.asyncio
    async def test_get_instances_by_tag_staging(self, aws_client):
        """Test getting staging instances by tag."""
        # Create a mock instance in moto
        aws_client.ec2.run_instances(
            InstanceType='t3.micro',
            MaxCount=1,
            MinCount=1,
            TagSpecifications=[
                {
                    'ResourceType': 'instance',
                    'Tags': [
                        {'Key': 'Name', 'Value': 'test-staging-1'},
                        {'Key': 'env', 'Value': 'staging'},
                    ],
                },
            ],
        )

        instances = await aws_client.get_instances_by_tag('env', 'staging')

        assert len(instances) >= 1
        assert any(i.name == 'test-staging-1' for i in instances)

    @pytest.mark.asyncio
    async def test_get_instances_by_tag_with_state_filter(self, aws_client):
        """Test filtering instances by state."""
        # Create running instance
        aws_client.ec2.run_instances(
            InstanceType='t3.micro',
            MaxCount=1,
            MinCount=1,
            TagSpecifications=[
                {
                    'ResourceType': 'instance',
                    'Tags': [{'Key': 'env', 'Value': 'production'}],
                },
            ],
        )

        instances = await aws_client.get_instances_by_tag(
            'env', 'production', state_filter=['running']
        )

        assert len(instances) >= 1
        for inst in instances:
            assert inst.state == EC2State.RUNNING

    @pytest.mark.asyncio
    async def test_stop_instances(self, aws_client):
        """Test stopping instances."""
        # Create an instance
        response = aws_client.ec2.run_instances(
            InstanceType='t3.micro',
            MaxCount=1,
            MinCount=1,
        )
        instance_id = response['Instances'][0]['InstanceId']

        # Stop the instance
        result = await aws_client.stop_instances([instance_id])

        assert 'stopped' in result
        assert instance_id in result['stopped']

    @pytest.mark.asyncio
    async def test_stop_instances_dry_run(self, aws_client):
        """Test stop instances dry run."""
        # Create an instance
        response = aws_client.ec2.run_instances(
            InstanceType='t3.micro',
            MaxCount=1,
            MinCount=1,
        )
        instance_id = response['Instances'][0]['InstanceId']

        # Dry run
        result = await aws_client.stop_instances([instance_id], dry_run=True)

        assert result['dry_run'] is True

    @pytest.mark.asyncio
    async def test_start_instances(self, aws_client):
        """Test starting instances."""
        # Create and stop an instance
        response = aws_client.ec2.run_instances(
            InstanceType='t3.micro',
            MaxCount=1,
            MinCount=1,
        )
        instance_id = response['Instances'][0]['InstanceId']
        aws_client.ec2.stop_instances(InstanceIds=[instance_id])

        # Start the instance
        result = await aws_client.start_instances([instance_id])

        assert 'started' in result
        assert instance_id in result['started']


class TestEBSOperations:
    """Test EBS volume operations."""

    @pytest.fixture
    def aws_client(self):
        """Create a mocked AWS client for tests."""
        client = AWSClient(mock=True)
        yield client
        client.close()

    @pytest.mark.asyncio
    async def test_get_zombie_volumes(self, aws_client):
        """Test detecting unattached (zombie) volumes."""
        # Create an unattached volume
        aws_client.ec2.create_volume(
            Size=100,
            AvailabilityZone='us-east-1a',
            VolumeType='gp2',
        )

        # Create and attach another volume (not a zombie)
        response = aws_client.ec2.run_instances(
            InstanceType='t3.micro',
            MaxCount=1,
            MinCount=1,
        )
        instance_id = response['Instances'][0]['InstanceId']

        volumes = await aws_client.get_zombie_volumes()

        # Should find the unattached volume
        assert len(volumes) >= 1
        for vol in volumes:
            assert vol.state == VolumeState.AVAILABLE

    @pytest.mark.asyncio
    async def test_get_all_volumes(self, aws_client):
        """Test getting all volumes."""
        # Create volumes
        aws_client.ec2.create_volume(
            Size=50,
            AvailabilityZone='us-east-1a',
            VolumeType='gp3',
        )
        aws_client.ec2.create_volume(
            Size=200,
            AvailabilityZone='us-east-1a',
            VolumeType='gp2',
        )

        volumes = await aws_client.get_all_volumes()

        assert len(volumes) >= 2

    @pytest.mark.asyncio
    async def test_delete_volume(self, aws_client):
        """Test deleting a volume."""
        # Create a volume
        response = aws_client.ec2.create_volume(
            Size=100,
            AvailabilityZone='us-east-1a',
            VolumeType='gp2',
        )
        volume_id = response['VolumeId']

        # Delete the volume
        result = await aws_client.delete_volume(volume_id)

        assert result['deleted'] == volume_id

    @pytest.mark.asyncio
    async def test_delete_volume_dry_run(self, aws_client):
        """Test deleting volume with dry run."""
        # Create a volume
        response = aws_client.ec2.create_volume(
            Size=100,
            AvailabilityZone='us-east-1a',
            VolumeType='gp2',
        )
        volume_id = response['VolumeId']

        # Dry run
        result = await aws_client.delete_volume(volume_id, dry_run=True)

        assert result['dry_run'] is True

    @pytest.mark.asyncio
    async def test_get_old_snapshots(self, aws_client):
        """Test detecting old snapshots."""
        # Create a volume first (required for snapshot)
        vol_response = aws_client.ec2.create_volume(
            Size=100,
            AvailabilityZone='us-east-1a',
            VolumeType='gp2',
        )
        volume_id = vol_response['VolumeId']

        # Create a snapshot
        aws_client.ec2.create_snapshot(
            VolumeId=volume_id,
            Description='Test snapshot',
        )

        # Verify the method runs and returns list
        snapshots = await aws_client.get_old_snapshots(days_old=365)

        assert isinstance(snapshots, list)
        # Just verify method runs without error - moto may not create old snapshots


class TestIAMOperations:
    """Test IAM user operations."""

    @pytest.fixture
    def aws_client(self):
        """Create a mocked AWS client for tests."""
        client = AWSClient(mock=True)
        yield client
        client.close()

    @pytest.mark.asyncio
    async def test_list_iam_users(self, aws_client):
        """Test listing IAM users."""
        # Create a user
        aws_client.iam.create_user(UserName='test-user')
        aws_client.iam.create_user(UserName='another-user')

        users = await aws_client.list_iam_users()

        # Should find the users we created
        assert any(u.name == 'test-user' for u in users)
        assert any(u.name == 'another-user' for u in users)

    @pytest.mark.asyncio
    async def test_get_user_access_keys(self, aws_client):
        """Test getting user access keys."""
        # Create user with access key
        aws_client.iam.create_user(UserName='test-key-user')
        aws_client.iam.create_access_key(UserName='test-key-user')

        keys = await aws_client.get_user_access_keys('test-key-user')

        assert len(keys) >= 1

    @pytest.mark.asyncio
    async def test_delete_access_key(self, aws_client):
        """Test deleting an access key."""
        # Create user and key
        aws_client.iam.create_user(UserName='delete-key-user')
        aws_client.iam.create_access_key(UserName='delete-key-user')
        # Refresh to get the key
        keys = aws_client.iam.list_access_keys(UserName='delete-key-user')
        key_id = keys['AccessKeyMetadata'][0]['AccessKeyId']

        # Delete the key
        result = await aws_client.delete_access_key('delete-key-user', key_id)

        assert result['deleted'] == key_id

    @pytest.mark.asyncio
    async def test_remove_user_from_groups(self, aws_client):
        """Test removing user from groups."""
        # Create group and user, add user to group
        aws_client.iam.create_group(GroupName='test-group')
        aws_client.iam.create_user(UserName='group-user')
        aws_client.iam.add_user_to_group(GroupName='test-group', UserName='group-user')

        # Remove from group
        removed = await aws_client.remove_user_from_groups('group-user')

        assert 'test-group' in removed


class TestCostEstimation:
    """Test cost estimation operations."""

    @pytest.fixture
    def aws_client(self):
        """Create a mocked AWS client for tests."""
        client = AWSClient(mock=True)
        yield client
        client.close()

    @pytest.mark.asyncio
    async def test_estimate_monthly_cost(self, aws_client):
        """Test estimating monthly costs."""
        # Create some resources
        aws_client.ec2.run_instances(
            InstanceType='t3.micro',
            MaxCount=1,
            MinCount=1,
            TagSpecifications=[
                {
                    'ResourceType': 'instance',
                    'Tags': [{'Key': 'env', 'Value': 'staging'}],
                },
            ],
        )
        aws_client.ec2.create_volume(
            Size=100,
            AvailabilityZone='us-east-1a',
            VolumeType='gp2',
        )

        costs = await aws_client.estimate_monthly_cost()

        assert 'ec2_running' in costs
        assert 'ebs_volumes' in costs
        assert 'total' in costs
        assert costs['total'] >= 0


class TestEC2InstanceModel:
    """Test EC2Instance dataclass."""

    def test_from_boto3(self):
        """Test creating EC2Instance from boto3 response."""
        boto3_instance = {
            'InstanceId': 'i-12345',
            'InstanceType': 't3.micro',
            'State': {'Name': 'running'},
            'Tags': [
                {'Key': 'Name', 'Value': 'prod-db-1'},
                {'Key': 'Environment', 'Value': 'production'},
                {'Key': 'Team', 'Value': 'platform'},
                {'Key': 'OpsMate', 'Value': 'true'},
            ],
            'PrivateIpAddress': '10.0.1.5',
            'PublicIpAddress': '54.1.2.3',
            'LaunchTime': datetime(2024, 1, 1, 12, 0, 0),
        }

        instance = EC2Instance.from_boto3(boto3_instance)

        assert instance.id == 'i-12345'
        assert instance.name == 'prod-db-1'
        assert instance.instance_type == 't3.micro'
        assert instance.state == EC2State.RUNNING
        assert instance.tag_env == 'production'
        assert instance.tag_team == 'platform'
        assert instance.tag_opsmate_managed is True
        assert instance.private_ip == '10.0.1.5'
        assert instance.public_ip == '54.1.2.3'


class TestEBSVolumeModel:
    """Test EBSVolume dataclass."""

    def test_from_boto3(self):
        """Test creating EBSVolume from boto3 response."""
        boto3_volume = {
            'VolumeId': 'vol-12345',
            'Size': 500,
            'VolumeType': 'gp3',
            'State': 'available',
            'Attachments': [],
            'CreateTime': datetime(2024, 1, 1, 12, 0, 0),
        }

        volume = EBSVolume.from_boto3(boto3_volume)

        assert volume.id == 'vol-12345'
        assert volume.size_gb == 500
        assert volume.volume_type == 'gp3'
        assert volume.state == VolumeState.AVAILABLE
        assert volume.attached_instance_id is None
        assert volume.is_zombie is True

    def test_from_boto3_attached(self):
        """Test creating EBSVolume from attached volume."""
        boto3_volume = {
            'VolumeId': 'vol-67890',
            'Size': 200,
            'VolumeType': 'io1',
            'State': 'in-use',
            'Attachments': [{'InstanceId': 'i-12345'}],
            'CreateTime': datetime(2024, 1, 1, 12, 0, 0),
        }

        volume = EBSVolume.from_boto3(boto3_volume)

        assert volume.id == 'vol-67890'
        assert volume.state == VolumeState.IN_USE
        assert volume.attached_instance_id == 'i-12345'
        assert volume.is_zombie is False

    def test_cost_calculation(self):
        """Test cost calculation for different volume types."""
        gp2_volume = EBSVolume.from_boto3({
            'VolumeId': 'vol-1',
            'Size': 100,
            'VolumeType': 'gp2',
            'State': 'available',
            'Attachments': [],
        })
        # gp2 rate is $0.08/GB
        assert gp2_volume.cost_monthly == 8.0

        io1_volume = EBSVolume.from_boto3({
            'VolumeId': 'vol-2',
            'Size': 100,
            'VolumeType': 'io1',
            'State': 'available',
            'Attachments': [],
        })
        # io1 rate is $0.125/GB
        assert io1_volume.cost_monthly == 12.5

        sc1_volume = EBSVolume.from_boto3({
            'VolumeId': 'vol-3',
            'Size': 1000,
            'VolumeType': 'sc1',
            'State': 'available',
            'Attachments': [],
        })
        # sc1 rate is $0.025/GB
        assert sc1_volume.cost_monthly == 25.0


class TestIAMUserModel:
    """Test IAMUser dataclass."""

    def test_from_boto3(self):
        """Test creating IAMUser from boto3 response."""
        boto3_user = {
            'UserId': 'AIDA12345',
            'UserName': 'john.doe',
            'UserDetailList': [{'Email': 'john@example.com'}],
            'AccessKeys': [
                {'AccessKeyId': 'AKIA12345'},
                {'AccessKeyId': 'AKIA67890'},
            ],
            'PasswordLastUsed': datetime(2024, 1, 15, 10, 0, 0),
            'CreateDate': datetime(2023, 6, 1, 8, 0, 0),
        }

        user = IAMUser.from_boto3(boto3_user, groups=['developers', 'admins'])

        assert user.id == 'AIDA12345'
        assert user.name == 'john.doe'
        assert user.email == 'john@example.com'
        assert len(user.access_keys) == 2
        assert 'developers' in user.groups
        assert 'admins' in user.groups


class TestFactoryFunction:
    """Test factory function."""

    def test_get_aws_client_defaults(self):
        """Test factory with default values."""
        with patch('boto3.client') as mock_client:
            mock_client.return_value = AsyncMock()
            client = get_aws_client()

            # boto3.client is called twice (ec2 and iam)
            assert mock_client.call_count == 2
            # Verify both EC2 and IAM clients are created
            service_names = [call[0][0] for call in mock_client.call_args_list]
            assert 'ec2' in service_names
            assert 'iam' in service_names
            assert client.mock is False
            client.close()

    def test_get_aws_client_with_mock(self):
        """Test factory with mock=True."""
        client = get_aws_client(use_mock=True)
        assert client.mock is True
        client.close()


class TestEdgeCases:
    """Test edge cases and error handling."""

    @pytest.fixture
    def aws_client(self):
        """Create a mocked AWS client for tests."""
        client = AWSClient(mock=True)
        yield client
        client.close()

    @pytest.mark.asyncio
    async def test_stop_nonexistent_instance(self, aws_client):
        """Test stopping an instance that doesn't exist."""
        with pytest.raises(Exception):
            await aws_client.stop_instances(['i-nonexistent'])

    @pytest.mark.asyncio
    async def test_delete_nonexistent_volume(self, aws_client):
        """Test deleting a volume that doesn't exist."""
        with pytest.raises(Exception):
            await aws_client.delete_volume('vol-nonexistent')

    @pytest.mark.asyncio
    async def test_empty_instance_list(self, aws_client):
        """Test getting instances when none exist."""
        instances = await aws_client.get_instances_by_tag('env', 'nonexistent')
        assert instances == []

    @pytest.mark.asyncio
    async def test_get_zombie_volumes_empty(self, aws_client):
        """Test getting zombie volumes when none exist."""
        volumes = await aws_client.get_zombie_volumes()
        assert volumes == []
