# Implementation Plan: Complete Intelligent Agent System

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                    FastAPI Application                           │
│  /health, /process_event, /feedback, /agents/*                  │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                    Intelligence Layer                            │
│  • ExecOpsAgent (context-aware, learning)                        │
│  • MultiAgent Supervisor (parallel/sequential/hierarchical)     │
│  • LangGraph StateGraph with Checkpointers                       │
└─────────────────────────────────────────────────────────────────┘
                              │
            ┌─────────────────┼─────────────────┐
            ▼                 ▼                 ▼
┌─────────────────┐ ┌─────────────────┐ ┌─────────────────┐
│   Redis         │ │   Neo4j         │ │   LLM           │
│ • Cache         │ │ • Graph Memory  │ │ • OpenRouter    │
│ • Checkpointer  │ │ • Relationships │ │ • Fallbacks     │
│ • Queue         │ │ • Entities      │ │ • Structured    │
└─────────────────┘ └─────────────────┘ └─────────────────┘
```

## Implementation Order (TDD)

### Phase 1: Core Infrastructure
1. **Redis Memory Store** - Persistent key-value for agent memory
2. **Circuit Breaker/Fallback** - Resilient LLM calls
3. **Pydantic Structured Output** - Type-safe responses

### Phase 2: API Endpoints
4. **Enhanced FastAPI** - Events, feedback, agent status, history

### Phase 3: LangGraph Integration
5. **Checkpointer Setup** - Redis-backed state persistence
6. **Evaluation Framework** - Metrics and tracking

### Phase 4: Autonomous Execution
7. **Scheduler** - Proactive background tasks

## File Structure Changes

```
src/ai_service/
├── agents/
│   ├── execops_agent.py      # (exists - enhance)
│   ├── multi_agent.py        # (exists - enhance)
│   ├── base.py               # NEW: Base agent with persistence
│   └── scheduler.py          # NEW: Autonomous task scheduler
├── memory/
│   ├── graph.py              # (exists - Neo4j)
│   └── redis_store.py        # NEW: Redis-backed memory
├── llm/
│   ├── openrouter.py         # (exists - enhance with structured)
│   └── fallback.py           # NEW: Circuit breaker, fallbacks
├── evaluation/
│   └── metrics.py            # NEW: Decision tracking
├── schemas/
│   └── decisions.py          # NEW: Pydantic decision schemas
└── main.py                   # (exists - extend endpoints)

tests/
├── test_redis_memory.py      # NEW
├── test_fallback.py          # NEW
├── test_structured_output.py # NEW
├── test_api_endpoints.py     # NEW
├── test_scheduler.py         # NEW
└── test_evaluation.py        # NEW
```

## Key Design Decisions

1. **Redis Checkpointer**: Use `langgraph.checkpoint.memory` for dev, Redis for prod
2. **Structured Output**: Pydantic models for all LLM responses
3. **Fallback Strategy**: OpenRouter → Ollama (local) → Rule-based
4. **Memory Hierarchy**: Hot (Redis) → Cold (Neo4j) → Warm (In-memory cache)
5. **Evaluation**: Track all decisions with human feedback for accuracy metrics

## Environment Variables (already in .env)
- `USE_REDIS_CHECKPOINTER=true`
- `AGENT_LEARNING_ENABLED=true`
- `AGENT_PROACTIVE_SCAN_INTERVAL=300`
