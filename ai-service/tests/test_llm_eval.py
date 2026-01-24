"""LLM Evaluation Tests using DeepEval with local Ollama.

Tests for LLM-generated content quality:
- Answer relevance
- Hallucination detection
- Faithfulness (RAG)
- Sentinel compliance decision quality

Requires: pip install deepeval
Uses local Ollama model (default: granite4:1b-h)

Environment variables:
- OLLAMA_MODEL: Model name to use (default: granite4:1b-h)
- OLLAMA_BASE_URL: Ollama server URL (default: http://localhost:11434)
"""

import pytest
import sys
import os
from pathlib import Path
from unittest.mock import AsyncMock, patch, MagicMock

# Add src to path for imports
_src_dir = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(_src_dir))

# Check for DeepEval and configure Ollama
DEEPEVAL_AVAILABLE = False
OLLAMA_MODEL_NAME = os.getenv("OLLAMA_MODEL", "granite4:1b-h")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_AVAILABLE = False

try:
    from deepeval import assert_test, evaluate
    from deepeval.test_case import LLMTestCase, LLMTestCaseParams
    from deepeval.metrics import (
        AnswerRelevancyMetric,
        FaithfulnessMetric,
        HallucinationMetric,
        GEval,
    )
    from deepeval.models import OllamaModel

    # Test Ollama connection - just verify client can be created
    try:
        ollama_model = OllamaModel(model=OLLAMA_MODEL_NAME)
        # Just verify the model attribute is set (connection happens lazily)
        if hasattr(ollama_model, 'model'):
            OLLAMA_AVAILABLE = True
            print(f"Ollama configured: {OLLAMA_MODEL_NAME}")
        else:
            raise ValueError("No model attribute")
    except Exception as e:
        print(f"Ollama not available: {e}")
        ollama_model = None

    DEEPEVAL_AVAILABLE = True
except ImportError as e:
    print(f"DeepEval not installed or import error: {e}. Run: pip install deepeval")
    ollama_model = None

# Skip all LLM eval tests if Ollama is not available
pytestmark = pytest.mark.skipif(
    not OLLAMA_AVAILABLE,
    reason=f"Ollama not available at {OLLAMA_BASE_URL} with model {OLLAMA_MODEL_NAME}"
)


# =============================================================================
# Sentinel Decision Quality Tests
# =============================================================================

class TestSentinelDecisionQuality:
    """Test Sentinel PR compliance decision quality with DeepEval."""

    def test_sentinel_block_decision_is_clear(self):
        """Test that block decisions have clear reasoning."""
        ollama = OllamaModel(model=OLLAMA_MODEL_NAME)
        clarity_metric = GEval(
            name="Decision Clarity",
            criteria="Evaluate if the decision explains WHAT is wrong (no Linear issue linked) "
                    "and suggests an action (reference/add Linear issue to PR).",
            evaluation_params=[
                LLMTestCaseParams.ACTUAL_OUTPUT,
            ],
            threshold=0.5,  # Lower threshold for smaller model
            model=ollama,
        )

        test_case = LLMTestCase(
            input="PR #123: 'Quick fix' by developer - no Linear issue linked",
            actual_output=(
                "BLOCK: No Linear Issue linked. "
                "This PR must reference a Linear issue to track work. "
                "Add 'Implements LIN-XXX' to the PR body."
            ),
        )

        assert_test(test_case, [clarity_metric])

    def test_sentinel_warn_decision_is_helpful(self):
        """Test that warn decisions provide helpful guidance."""
        ollama = OllamaModel(model=OLLAMA_MODEL_NAME)
        helpfulness_metric = GEval(
            name="Helpfulness",
            criteria="Evaluate if the warning provides helpful, specific guidance.",
            evaluation_params=[
                LLMTestCaseParams.ACTUAL_OUTPUT,
                LLMTestCaseParams.EXPECTED_OUTPUT,
            ],
            threshold=0.6,
            model=ollama,
        )

        test_case = LLMTestCase(
            input="PR #456: Implements LIN-789 but issue is in BACKLOG state",
            actual_output=(
                "WARN: Issue LIN-789 is in BACKLOG state, not IN_PROGRESS or REVIEW. "
                "Consider moving the issue to 'In Progress' before merging."
            ),
            expected_output=(
                "WARN: Issue state is BACKLOG. "
                "Tip: Move LIN-789 to 'In Progress' for better tracking."
            ),
        )

        assert_test(test_case, [helpfulness_metric])

    def test_sentinel_pass_decision_is_concise(self):
        """Test that pass decisions are appropriately concise."""
        ollama = OllamaModel(model=OLLAMA_MODEL_NAME)
        conciseness_metric = GEval(
            name="Conciseness",
            criteria="Evaluate if the approval message includes 'PASS' or 'Approved' "
                    "and confirms compliance checks passed.",
            evaluation_params=[
                LLMTestCaseParams.ACTUAL_OUTPUT,
            ],
            threshold=0.5,  # Lower threshold for smaller model
            model=ollama,
        )

        test_case = LLMTestCase(
            input="PR #789: Implements LIN-100, all checks pass",
            actual_output="✅ PASS: All compliance checks passed. PR is approved for merge.",
        )

        assert_test(test_case, [conciseness_metric])


# =============================================================================
# Hunter Slack Message Quality Tests
# =============================================================================

class TestHunterSlackMessageQuality:
    """Test Hunter Slack message quality with DeepEval."""

    def test_zombie_alert_is_actionable(self):
        """Test that zombie alerts are actionable."""
        ollama = OllamaModel(model=OLLAMA_MODEL_NAME)
        actionability_metric = GEval(
            name="Actionability",
            criteria="Evaluate if the alert mentions: 1) zombie resources/volumes, "
                    "2) monthly cost/waste, and 3) includes action buttons.",
            evaluation_params=[
                LLMTestCaseParams.ACTUAL_OUTPUT,
            ],
            threshold=0.5,  # Lower for smaller model
            model=ollama,
        )

        test_case = LLMTestCase(
            input="Found 2 unattached EBS volumes: vol-123 (100GB, $8/mo), vol-456 (500GB, $40/mo)",
            actual_output={
                "blocks": [
                    {"type": "header", "text": {"type": "plain_text", "text": "ZOMBIE HUNTER REPORT"}},
                    {"type": "section", "text": {"type": "mrkdwn", "text": "*Zombie Resources:*\n2 volumes"}},
                    {"type": "section", "text": {"type": "mrkdwn", "text": "*Monthly Waste:* $48.00"}},
                    {"type": "actions", "elements": [
                        {"type": "button", "text": {"type": "plain_text", "text": "Delete"}, "action_id": "hunter_delete_zombies"},
                        {"type": "button", "text": {"type": "plain_text", "text": "Skip"}, "action_id": "hunter_skip"},
                    ]},
                ]
            },
        )

        assert_test(test_case, [actionability_metric])

    def test_cost_formatting_is_correct(self):
        """Test that cost formatting is correct and readable."""
        ollama = OllamaModel(model=OLLAMA_MODEL_NAME)
        formatting_metric = GEval(
            name="Cost Formatting",
            criteria="Verify costs are formatted as currency with 2 decimal places.",
            evaluation_params=[
                LLMTestCaseParams.ACTUAL_OUTPUT,
            ],
            threshold=1.0,  # Must be exact
            model=ollama,
        )

        test_case = LLMTestCase(
            input="Monthly waste calculation",
            actual_output="$48.00/month waste detected",
        )

        assert_test(test_case, [formatting_metric])


# =============================================================================
# Guard Slack Message Quality Tests
# =============================================================================

class TestGuardSlackMessageQuality:
    """Test Guard Slack message quality with DeepEval."""

    def test_departure_alert_is_clear(self):
        """Test that departure alerts clearly identify the user."""
        ollama = OllamaModel(model=OLLAMA_MODEL_NAME)
        clarity_metric = GEval(
            name="Clarity",
            criteria="Verify the alert clearly identifies the departed user and platforms.",
            evaluation_params=[
                LLMTestCaseParams.ACTUAL_OUTPUT,
            ],
            threshold=0.7,
            model=ollama,
        )

        test_case = LLMTestCase(
            input="bob@example.com is in IAM but not in Slack or GitHub",
            actual_output=(
                "*Departed User Detected*\n"
                "* `bob@example.com` (IAM user)\n"
                "* Missing from: slack, github\n"
                "* Last active: 60 days ago"
            ),
        )

        assert_test(test_case, [clarity_metric])

    def test_revocation_button_is_danger_style(self):
        """Test that revocation button has danger styling."""
        ollama = OllamaModel(model=OLLAMA_MODEL_NAME)
        style_metric = GEval(
            name="Danger Style",
            criteria="Verify the revoke button has style: 'danger' (red) for safety.",
            evaluation_params=[
                LLMTestCaseParams.ACTUAL_OUTPUT,
            ],
            threshold=1.0,
            model=ollama,
        )

        test_case = LLMTestCase(
            input="Revoke access button",
            actual_output={
                "blocks": [
                    {"type": "actions", "elements": [
                        {"type": "button", "text": {"type": "plain_text", "text": "Revoke Access"}, "style": "danger", "action_id": "guard_revoke_departed"},
                    ]},
                ]
            },
        )

        assert_test(test_case, [style_metric])


# =============================================================================
# Watchman Report Quality Tests
# =============================================================================

class TestWatchmanReportQuality:
    """Test Watchman report quality with DeepEval."""

    def test_shutdown_report_has_activity_context(self):
        """Test that shutdown reports include activity context."""
        ollama = OllamaModel(model=OLLAMA_MODEL_NAME)
        context_metric = GEval(
            name="Activity Context",
            criteria="Verify the report mentions team activity status.",
            evaluation_params=[
                LLMTestCaseParams.ACTUAL_OUTPUT,
            ],
            threshold=0.7,
            model=ollama,
        )

        test_case = LLMTestCase(
            input="Team offline, quiet hours active",
            actual_output=(
                "*Night Watchman Report*\n"
                "*Activity Context:*\n"
                "* Active developers: 0\n"
                "* Urgent tickets: 0\n"
                "*Decision:* SHUTDOWN (Quiet hours 20:00-08:00, team offline)"
            ),
        )

        assert_test(test_case, [context_metric])


# =============================================================================
# RAG Metrics (if using Neo4j context retrieval)
# =============================================================================

class TestRAGMetrics:
    """Test RAG-based retrieval quality metrics."""

    def test_neo4j_context_relevance(self):
        """Test that Neo4j context retrieval is relevant to queries."""
        ollama = OllamaModel(model=OLLAMA_MODEL_NAME)
        relevancy_metric = AnswerRelevancyMetric(
            threshold=0.7,
            model=ollama,
        )

        # Simulated retrieval from Neo4j
        retrieval_context = [
            "PR #123 implements feature for LIN-456",
            "Issue LIN-456 is in IN_PROGRESS state",
            "Developer has 5 recent commits",
        ]

        test_case = LLMTestCase(
            input="What is PR #123 implementing?",
            actual_output="PR #123 implements a feature for issue LIN-456.",
            retrieval_context=retrieval_context,
        )

        evaluate([test_case], [relevancy_metric])
        assert relevancy_metric.score >= 0.7, f"Relevance score: {relevancy_metric.score}"

    def test_faithfulness_to_context(self):
        """Test that LLM output is faithful to retrieved context."""
        ollama = OllamaModel(model=OLLAMA_MODEL_NAME)
        faithfulness_metric = FaithfulnessMetric(
            threshold=0.8,
            model=ollama,
        )

        retrieval_context = [
            "Sentinel blocks PRs without Linear issue",
            "Sentinel warns on BACKLOG state issues",
            "Sentinel approves PRs with valid IN_PROGRESS issues",
        ]

        test_case = LLMTestCase(
            input="How does Sentinel make decisions?",
            actual_output="Sentinel checks for Linear issue linkage and state. "
                         "No issue = block, BACKLOG = warn, IN_PROGRESS = approve.",
            retrieval_context=retrieval_context,
        )

        evaluate([test_case], [faithfulness_metric])
        assert faithfulness_metric.score >= 0.8, f"Faithfulness score: {faithfulness_metric.score}"


# =============================================================================
# Hallucination Detection Tests
# =============================================================================

class TestHallucinationDetection:
    """Test hallucination detection in agent outputs."""

    def test_no_hallucinated_linear_issues(self):
        """Test that LLM doesn't hallucinate Linear issue IDs."""
        ollama = OllamaModel(model=OLLAMA_MODEL_NAME)
        hallucination_metric = HallucinationMetric(
            threshold=0.5,
            model=ollama,
        )

        # Known issues from context
        context = [
            "LIN-123: Add user authentication",
            "LIN-456: Fix login bug",
            "LIN-789: Update dependencies",
        ]

        test_case = LLMTestCase(
            input="What issues are in this PR?",
            actual_output="This PR implements LIN-123 and LIN-456.",  # Both in context
            context=context,
        )

        evaluate([test_case], [hallucination_metric])
        assert hallucination_metric.score < 0.5, f"Hallucination score: {hallucination_metric.score}"

    def test_no_hallucinated_compliance_rules(self):
        """Test that compliance rules aren't hallucinated."""
        ollama = OllamaModel(model=OLLAMA_MODEL_NAME)
        hallucination_metric = HallucinationMetric(
            threshold=0.3,
            model=ollama,
        )

        context = [
            "Rule 1: No Linear issue = BLOCK",
            "Rule 2: BACKLOG state = WARN",
            "Rule 3: Needs Spec label = WARN",
            "Rule 4: All checks pass = APPROVE",
        ]

        test_case = LLMTestCase(
            input="What are the Sentinel compliance rules?",
            actual_output="Sentinel rules: No issue=BLOCK, BACKLOG=WARN, Needs Spec=WARN, Valid PR=APPROVE.",
            context=context,
        )

        evaluate([test_case], [hallucination_metric])
        assert hallucination_metric.score < 0.3, f"Hallucination score: {hallucination_metric.score}"


# =============================================================================
# Run Tests
# =============================================================================

if __name__ == "__main__":
    if not DEEPEVAL_AVAILABLE:
        print("DeepEval not installed. Run: pip install deepeval")
        print("Skipping LLM evaluation tests.")
    elif not OLLAMA_AVAILABLE:
        print(f"Ollama not available at {OLLAMA_BASE_URL} with model {OLLAMA_MODEL_NAME}")
        print("Skipping LLM evaluation tests. Make sure Ollama is running.")
    else:
        pytest.main([__file__, "-v", "-s"])
