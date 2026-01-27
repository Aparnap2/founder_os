"""Test SOP Loader and Validator."""

import pytest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
import tempfile
import os


class TestSOPLoader:
    """Test SOPLoader class."""

    @pytest.fixture
    def temp_sop_dir(self):
        """Create temporary SOP directory with test policies."""
        with tempfile.TemporaryDirectory() as tmpdir:
            # Create test policy files
            (Path(tmpdir) / "deployment_policy.md").write_text("""
# Deployment Policy

## Friday Rule
Friday deploys after 4PM are BLOCKED.

## Exceptions
Emergency hotfixes are ALWAYS allowed.

## Review Requirements
- All PRs must have Linear issue
- Tests must pass
""")
            (Path(tmpdir) / "finance_policy.md").write_text("""
# Finance Policy

## Invoice Approval
Invoices under $1000: Auto-approve
Invoices $1000-$10000: Manager approval
Invoices over $10000: Director approval

## Expense Limits
Daily limit: $500
Monthly limit: $10000
""")
            yield tmpdir

    def test_init_default_directory(self):
        """Test loader initializes with default directory."""
        from ai_service.sop.loader import SOPLoader

        loader = SOPLoader()
        assert loader.sop_dir == Path("data/sops")

    def test_init_custom_directory(self):
        """Test loader with custom directory."""
        from ai_service.sop.loader import SOPLoader

        loader = SOPLoader(sop_dir="/custom/path")
        assert loader.sop_dir == Path("/custom/path")

    @pytest.mark.asyncio
    async def test_get_full_policy_found(self, temp_sop_dir):
        """Test loading existing policy."""
        from ai_service.sop.loader import SOPLoader

        loader = SOPLoader(sop_dir=temp_sop_dir)
        content = await loader.get_full_policy("deployment_policy")

        assert "Friday deploys after 4PM are BLOCKED" in content
        assert len(content) > 0

    @pytest.mark.asyncio
    async def test_get_full_policy_not_found(self, temp_sop_dir):
        """Test loading non-existent policy."""
        from ai_service.sop.loader import SOPLoader

        loader = SOPLoader(sop_dir=temp_sop_dir)
        content = await loader.get_full_policy("nonexistent_policy")

        assert content == ""

    @pytest.mark.asyncio
    async def test_get_deployment_rules(self, temp_sop_dir):
        """Test getting deployment rules."""
        from ai_service.sop.loader import SOPLoader

        loader = SOPLoader(sop_dir=temp_sop_dir)
        content = await loader.get_deployment_rules()

        assert "Friday deploys" in content

    @pytest.mark.asyncio
    async def test_get_finance_rules(self, temp_sop_dir):
        """Test getting finance rules."""
        from ai_service.sop.loader import SOPLoader

        loader = SOPLoader(sop_dir=temp_sop_dir)
        content = await loader.get_finance_rules()

        assert "Invoice Approval" in content

    @pytest.mark.asyncio
    async def test_list_available_policies(self, temp_sop_dir):
        """Test listing available policies."""
        from ai_service.sop.loader import SOPLoader

        loader = SOPLoader(sop_dir=temp_sop_dir)
        policies = await loader.list_available_policies()

        assert "deployment_policy" in policies
        assert "finance_policy" in policies

    @pytest.mark.asyncio
    async def test_list_available_policies_empty_dir(self):
        """Test listing policies in empty directory."""
        from ai_service.sop.loader import SOPLoader

        with tempfile.TemporaryDirectory() as tmpdir:
            loader = SOPLoader(sop_dir=tmpdir)
            policies = await loader.list_available_policies()

            assert policies == []

    @pytest.mark.asyncio
    async def test_list_available_policies_nonexistent_dir(self):
        """Test listing policies in non-existent directory."""
        from ai_service.sop.loader import SOPLoader

        loader = SOPLoader(sop_dir="/nonexistent/path")
        policies = await loader.list_available_policies()

        assert policies == []

    @pytest.mark.asyncio
    async def test_find_similar_past_cases_no_store(self, temp_sop_dir):
        """Test past case search with no vector store."""
        from ai_service.sop.loader import SOPLoader

        loader = SOPLoader(sop_dir=temp_sop_dir)
        results = await loader.find_similar_past_cases(None, "query")

        assert results == []

    @pytest.mark.asyncio
    async def test_find_similar_past_cases_with_store(self, temp_sop_dir):
        """Test past case search with vector store."""
        from ai_service.sop.loader import SOPLoader

        # Mock vector store
        mock_store = AsyncMock()
        mock_result = MagicMock()
        mock_result.rule = "Deploy on Friday = Block"
        mock_result.similarity = 0.95
        mock_store.search = AsyncMock(return_value=[mock_result])

        loader = SOPLoader(sop_dir=temp_sop_dir)
        results = await loader.find_similar_past_cases(mock_store, "Friday deploy", limit=3)

        assert len(results) == 1
        assert results[0]["rule"] == "Deploy on Friday = Block"
        assert results[0]["similarity"] == 0.95

    @pytest.mark.asyncio
    async def test_find_similar_past_cases_error(self, temp_sop_dir):
        """Test past case search handles errors."""
        from ai_service.sop.loader import SOPLoader

        mock_store = AsyncMock()
        mock_store.search = AsyncMock(side_effect=Exception("Search failed"))

        loader = SOPLoader(sop_dir=temp_sop_dir)
        results = await loader.find_similar_past_cases(mock_store, "query")

        assert results == []


class TestGetSOPLoader:
    """Test get_sop_loader convenience function."""

    def test_get_sop_loader_default(self):
        """Test getting loader with default directory."""
        from ai_service.sop.loader import get_sop_loader

        with patch('ai_service.sop.loader.Path') as mock_path:
            mock_path.return_value = Path("data/sops")
            loader = get_sop_loader()

            assert loader.sop_dir == Path("data/sops")

    def test_get_sop_loader_custom(self):
        """Test getting loader with custom directory."""
        from ai_service.sop.loader import get_sop_loader

        loader = get_sop_loader("/custom")
        assert loader.sop_dir == Path("/custom")

    def test_get_sop_loader_none(self):
        """Test getting loader with None (uses default)."""
        from ai_service.sop.loader import get_sop_loader

        loader = get_sop_loader(None)
        assert loader.sop_dir == Path("data/sops")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
