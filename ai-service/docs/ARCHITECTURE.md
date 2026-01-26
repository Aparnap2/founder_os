# ExecOps AI Service Architecture

Context-aware, proactive, obedient vertical agentic AI system for SaaS founders.

## Overview

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           ExecOps AI Service                                 │
│                    Context-Aware Proactive Vertical Agents                   │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
        ┌─────────────────────────────┼─────────────────────────────┐
        ▼                             ▼                             ▼
┌───────────────┐           ┌─────────────────┐           ┌─────────────────┐
│    FastAPI    │           │   Intelligence  │           │   Observability │
│   Endpoints   │           │     Layer       │           │   & Metrics     │
└───────────────┘           └─────────────────┘           └─────────────────┘
                                      │
        ┌─────────────────────────────┼─────────────────────────────┐
        ▼                             ▼                             ▼
┌───────────────┐           ┌─────────────────┐           ┌─────────────────┐
│    Redis      │           │     Neo4j       │           │  LLM Stack      │
│   Memory      │           │   Graph Memory  │           │  OpenRouter     │
│   (Hot)       │           │   (Relations)   │           │  + Ollama       │
└───────────────┘           └─────────────────┘           └─────────────────┘
```

## Core Components

### 1. Agents (`src/ai_service/agents/`)

| Agent | Purpose | Capabilities |
|-------|---------|--------------|
| **Sentinel** | PR compliance & deployment policies | Linear-GitHub integration, SOP validation, risk scoring |
| **Watchman** | Night Watchman | Auto-shutdown staging, quiet hours, team availability |
| **Hunter** | Zombie Hunter | AWS resource cleanup, EBS volumes, snapshots |
| **Guard** | Access Guard | IAM revocation, departed user detection |
| **CFO** | Budget analysis | Invoice approval, spending patterns |
| **CTO** | Tech debt analysis | Code review, debt tracking |

#### Agent Structure
```
agents/
├── sentinel/           # PR compliance agent
│   ├── graph.py        # LangGraph definition
│   ├── nodes.py        # Agent nodes (analyze, decide, act)
│   ├── state.py        # Pydantic state model
│   └── __init__.py
├── watchman/           # Staging auto-shutdown
├── hunter/             # AWS cleanup
├── guard/              # Access management
└── multi_agent.py      # Multi-agent supervisor/orchestrator
```

### 2. Memory System (`src/ai_service/memory/`)

#### Redis Memory Store
- **Hot storage** for agent context and recent decisions
- TTL-based expiry for automatic cleanup
- Pattern-based recall for searching memories
- Connection pooling and singleton pattern

```python
from ai_service.memory.redis_store import RedisMemoryStore, AgentMemoryMixin

class MyAgent(AgentMemoryMixin):
    pass

agent = MyAgent()
agent.remember("user_preference", {"theme": "dark"})
agent.recall("user_preference")
```

#### Neo4j Graph Memory
- **Cold storage** for entity relationships
- Temporal context tracking
- Graph-based reasoning

### 3. LLM Stack (`src/ai_service/llm/`)

#### Fallback Chain Architecture
```
Request → OpenRouter → [FAIL] → Ollama (local) → [FAIL] → Rule-based
              │              │               │
              ▼              ▼               ▼
         (Primary)     (Fallback 1)    (Fallback 2)
```

#### Circuit Breaker
- Prevents cascading failures
- States: CLOSED → OPEN → HALF_OPEN
- Auto-recovery after timeout

#### ResilientLLMClient
```python
from ai_service.llm.fallback import ResilientLLMClient

client = ResilientLLMClient()
result = await client.chat(messages=[...])
# Automatically falls back if OpenRouter fails
```

### 4. Evaluation Framework (`src/ai_service/evaluation/`)

#### Decision Tracking
```python
from ai_service.evaluation.metrics import DecisionRecord, DecisionStore

# Record a decision
decision = DecisionRecord(
    decision_id="dec_123",
    agent="sentinel",
    event_type="pr_opened",
    action="APPROVE",
    confidence=0.85,
    reasoning="All checks passed"
)

# Add human feedback
decision.record_feedback("correct", "Agent made right call")
```

#### Metrics
- **Accuracy**: Percentage of decisions approved by humans
- **Confidence Calibration**: How well confidence matches actual accuracy
- **A/B Testing**: Compare agent variants

### 5. Integrations (`src/ai_service/integrations/`)

| Integration | Purpose |
|-------------|---------|
| **GitHub** | PR events, status checks, repository access |
| **Slack** | Alerts, approval workflows, notifications |
| **AWS** | EC2 management, EBS volumes, cost analysis |
| **Stripe** | Invoice processing, payment verification |
| **Neo4j** | Graph database for relationships |

### 6. SOP System (`src/ai_service/sop/`)

Policy-based decision making:
- `deployment_policy.md`: PR requirements, Friday rules, risk thresholds
- `finance_policy.md`: Invoice approval limits, spending rules

## Project Structure

```
ai-service/
├── src/ai_service/
│   ├── agents/              # Vertical agents (Sentinel, Hunter, Guard, etc.)
│   │   ├── sentinel/        # PR compliance
│   │   ├── watchman/        # Night Watchman
│   │   ├── hunter/          # Zombie Hunter
│   │   ├── guard/           # Access Guard
│   │   ├── multi_agent.py   # Agent orchestration
│   │   └── execops_agent.py # Main agent facade
│   ├── memory/              # Memory systems
│   │   ├── redis_store.py   # Redis-backed memory (hot)
│   │   ├── graph.py         # Neo4j graph memory (cold)
│   │   └── vector_store.py  # Vector embeddings
│   ├── llm/                 # LLM stack
│   │   ├── openrouter.py    # OpenRouter API client
│   │   ├── service.py       # Ollama local models
│   │   └── fallback.py      # Circuit breaker & fallbacks
│   ├── evaluation/          # Metrics & decision tracking
│   │   └── metrics.py       # Decision records, accuracy calc
│   ├── integrations/        # External services
│   │   ├── github.py        # GitHub API
│   │   ├── slack.py         # Slack webhooks
│   │   ├── aws.py           # AWS EC2/EBS
│   │   └── stripe.py        # Payments
│   ├── sop/                 # Standard Operating Procedures
│   │   ├── loader.py        # Policy loading
│   │   └── validator.py     # Rule validation
│   ├── graphs/              # LangGraph workflows
│   │   └── vertical_agents.py
│   ├── webhooks/            # Event handlers
│   │   └── github.py
│   └── main.py              # FastAPI application
├── tests/
│   ├── unit/                # Unit tests
│   ├── integration/         # Integration tests
│   ├── test_redis_memory.py # Memory store tests
│   ├── test_fallback.py     # Circuit breaker tests
│   ├── test_evaluation.py   # Metrics tests
│   └── test_llm_eval.py     # LLM evaluation tests
├── docs/                    # Documentation
│   ├── ARCHITECTURE.md      # This file
│   ├── GUIDES.md            # How-to guides
│   └── API.md               # API reference
├── scripts/                 # Utility scripts
└── pyproject.toml
```

## API Endpoints

### Webhook Endpoints
| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/v1/webhook/github` | POST | Handle GitHub PR events |
| `/api/v1/webhook/slack` | POST | Handle Slack interactions |

### Agent Endpoints
| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/v1/agents` | GET | List all agents |
| `/api/v1/agents/{id}` | GET | Get agent status |
| `/api/v1/agents/{id}/feedback` | POST | Submit feedback on decision |

### Event Processing
| Endpoint | Method | Description |
|----------|--------|-------------|
| `/process_event` | POST | Route event to appropriate agent |
| `/feedback` | POST | Record human feedback |

### Health & Metrics
| Endpoint | Method | Description |
|----------|--------|-------------|
| `/health` | GET | Service health check |
| `/metrics` | GET | Prometheus metrics |
| `/api/v1/analytics` | GET | Query analytics data |

## Environment Variables

```bash
# Core
GITHUB_TOKEN=ghp_xxx
SLACK_WEBHOOK_URL=https://hooks.slack.com/...

# Database
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=echoteam123
REDIS_URL=redis://localhost:6380
DATABASE_URL=postgresql://postgres:postgres@localhost:5432/postgres

# LLM
OPENROUTER_API_KEY=sk-or-v1-xxx
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=tomng/lfm2.5-instruct:1.2b

# Feature Flags
USE_LLM_COMPLIANCE=true
USE_REDIS_CHECKPOINTER=true
AGENT_LEARNING_ENABLED=true
```

## Infrastructure Requirements

| Service | Port | Purpose |
|---------|------|---------|
| Neo4j | 7687/7474 | Graph database |
| Redis | 6380 | Memory store |
| PostgreSQL | 5432 | LangGraph checkpointer |
| Ollama | 11434 | Local LLM inference |

## Getting Started

```bash
# Install dependencies
cd ai-service
source .venv/bin/activate
uv sync

# Start infrastructure
docker run -d --name echoteam-neo4j -p 7687:7687 -p 7474:7474 \
  -e NEO4J_AUTH=neo4j/echoteam123 neo4j:5.14

docker run -d --name echoteam-redis -p 6380:6379 redis:7-alpine

# Run service
uvicorn ai_service.main:app --reload --port 8000

# Run tests
pytest tests/ -v
```
