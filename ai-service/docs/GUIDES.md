# Developer Guides

## Adding a New Agent

### 1. Create Agent Directory
```bash
mkdir -p src/ai_service/agents/new_agent
```

### 2. Define State Model (`state.py`)
```python
from pydantic import BaseModel
from typing import Optional

class NewAgentState(BaseModel):
    event_data: dict
    decision: Optional[str] = None
    confidence: float = 0.0
    reasoning: str = ""
```

### 3. Define Nodes (`nodes.py`)
```python
from langgraph.graph import StateGraph

async def analyze(state: NewAgentState) -> NewAgentState:
    # Analysis logic
    return state

async def decide(state: NewAgentState) -> NewAgentState:
    # Decision logic
    return state

def create_graph() -> StateGraph:
    graph = StateGraph(NewAgentState)
    graph.add_node("analyze", analyze)
    graph.add_node("decide", decide)
    graph.set_entry_point("analyze")
    graph.add_edge("analyze", "decide")
    return graph.compile()
```

### 4. Register in Multi-Agent (`src/ai_service/agents/multi_agent.py`)
```python
from .new_agent import create_graph as create_new_agent

AGENT_REGISTRY = {
    "new_agent": create_new_agent,
    # ... existing agents
}
```

### 5. Add Tests
```python
# tests/test_new_agent.py
import pytest
from ai_service.agents.new_agent import create_graph

@pytest.mark.asyncio
async def test_new_agent_decision():
    graph = create_graph()
    result = await graph.ainvoke({"event_data": {...}})
    assert result.decision is not None
```

## Writing LLM Evaluations

### 1. Create Evaluation Test
```python
# tests/test_llm_eval.py
import pytest
from ai_service.llm.service import OllamaClient

@pytest.mark.asyncio
async def test_pr_decision():
    client = OllamaClient()
    result = await client.analyze_pr({
        "title": "feat: add new feature",
        "body": "This adds...",
    })
    assert result.decision in ["APPROVE", "WARN", "BLOCK"]
```

### 2. Run with Specific Model
```bash
OLLAMA_MODEL=tomng/lfm2.5-instruct:1.2b pytest tests/test_llm_eval.py -v
```

## Using Redis Memory Store

### Basic Usage
```python
from ai_service.memory.redis_store import RedisMemoryStore

store = RedisMemoryStore()

# Store with TTL (24 hours)
await store.store("user:123", {"name": "John"}, ttl_seconds=86400)

# Recall by key
value = await store.recall("user:123")

# Pattern-based recall
memories = await store.recall_by_pattern("user:*")
```

### Adding Memory to Agent
```python
from ai_service.memory.redis_store import AgentMemoryMixin

class MyAgent(AgentMemoryMixin):
    pass

agent = MyAgent()
agent.remember("context", {...})
agent.recall("context")
```

## Circuit Breaker Usage

### Manual Control
```python
from ai_service.llm.fallback import CircuitBreaker, CircuitState

breaker = CircuitBreaker(failure_threshold=3, recovery_timeout=30.0)

try:
    await breaker.call(my_function)
    await breaker.record_success()
except Exception:
    await breaker.record_failure()
```

### Using Decorator
```python
from ai_service.llm.fallback import with_circuit_breaker

@with_circuit_breaker(breaker)
async def risky_operation():
    return await external_service_call()
```

## Recording Feedback

### Submit Decision Feedback
```python
from ai_service.evaluation.metrics import DecisionStore

store = DecisionStore()
await store.record_feedback(
    decision_id="dec_123",
    feedback="correct",  # or "incorrect"
    reasoning="Agent made the right call"
)
```

### Calculate Accuracy
```python
from ai_service.evaluation.metrics import AccuracyCalculator

accuracy = await AccuracyCalculator.calculate(
    agent="sentinel",
    time_window_days=30
)
print(f"Accuracy: {accuracy.percentage:.1%}")
```

## Running Tests

### All Tests
```bash
pytest tests/ -v
```

### By Category
```bash
pytest tests/unit/ -v          # Unit tests
pytest tests/integration/ -v    # Integration tests
pytest tests/test_redis_memory.py -v  # Specific file
```

### With Coverage
```bash
pytest tests/ --cov=ai_service --cov-report=term-missing
```

### LLM Evaluation Tests
```bash
# Full evaluation
pytest tests/test_llm_eval.py -v

# Quick smoke test
pytest tests/test_llm_eval_quick.py -v
```

## Debugging Tips

### Enable Verbose Logging
```bash
LOG_LEVEL=DEBUG python -m ai_service.main
```

### Check Circuit Breaker Status
```python
from ai_service.llm.fallback import CircuitBreaker

breaker = CircuitBreaker()
print(f"State: {breaker.state}")
print(f"Failures: {breaker.failure_count}")
```

### Redis Connection Test
```python
from ai_service.memory.redis_store import RedisClientSingleton

connected = await RedisClientSingleton.health_check()
print(f"Redis connected: {connected}")
```
