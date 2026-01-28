"""Quick LLM eval test - runs one eval to verify integration works."""

import os
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "granite4:1b-h")

print(f"Testing LLM: {OLLAMA_MODEL}")

def test_geval_basic():
    """Basic GEval test with lenient criteria."""
    from deepeval.test_case import LLMTestCase, LLMTestCaseParams
    from deepeval.metrics import GEval
    from deepeval import assert_test
    from deepeval.models import OllamaModel

    ollama = OllamaModel(model=OLLAMA_MODEL)

    metric = GEval(
        name="Basic Comprehension",
        criteria="Does the output answer the question simply?",
        evaluation_params=[LLMTestCaseParams.ACTUAL_OUTPUT],
        threshold=0.1,  # Very lenient
        model=ollama,
    )
    test_case = LLMTestCase(
        input="What color is the sky?",
        actual_output="Blue",
    )
    assert_test(test_case, [metric])
    print("✓ test_geval_basic passed")

if __name__ == "__main__":
    test_geval_basic()
    print(f"\n✓ LLM eval working with {OLLAMA_MODEL}")
