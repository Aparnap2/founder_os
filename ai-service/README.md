# ExecOps AI Service

AI-powered internal operating system for SaaS founders. Core of EchoTeam platform.

## Context-Aware Proactive Vertical Agentic AI

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    ExecOps Intelligence Layer                            │
│   Context-Aware • Proactive • Obedient • Vertical • Agentic             │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
     ┌──────────────────────────────┼──────────────────────────────┐
     ▼                              ▼                              ▼
┌─────────┐                  ┌───────────┐                  ┌───────────┐
│ Sentinel│                  │  Hunter   │                  │   Guard   │
│   PR    │                  │   AWS     │                  │   Access  │
│Compliance                  │  Cleanup  │                  │ Management│
└─────────┘                  └───────────┘                  └───────────┘
```

## Agents

| Agent | Purpose | Status |
|-------|---------|--------|
| **Sentinel** | PR compliance & deployment policies | Active |
| **Watchman** | Auto-shutdown staging when offline | Active |
| **Hunter** | Find & cleanup unattached AWS resources | Active |
| **Guard** | Revoke access on team departure | Active |
| **CFO** | Budget analysis & invoice approval | Active |
| **CTO** | Code review & tech debt analysis | Active |

### Sentinel: PR Compliance Agent

Enforces deployment compliance by analyzing PRs against SOP policies:

- **Linear-GitHub Integration**: Links PRs to Linear issues
- **SOP Compliance**: Validates against deployment policies
- **Risk Scoring**: Calculates risk from graph context (Neo4j)
- **LLM-Powered**: Uses OpenRouter + local Ollama models with fallback

### Watchman: Night Watchman

Auto-shutdown staging instances when:
- Team is offline (no commits in 30 min)
- Within quiet hours (configurable, default 8PM-8AM)
- No urgent tickets in progress

### Hunter: Zombie Hunter

Finds unattached AWS resources:
- EBS volumes with no attached instances
- Old snapshots not referenced by volumes
- Reports monthly waste with Slack alerts

### Guard: Access Guard

Detects departed team members:
- IAM users not in Slack/GitHub
- Inactive users (90+ days no activity)
- Revoke access with Slack approval workflow

## Intelligence Infrastructure

### Persistent Memory (Redis)
- Key-value storage with TTL support
- Pattern-based memory recall
- Agent memory mixin for easy integration

### Fallback Chain (LLM)
```
Request → OpenRouter → [rate limit/error] → Ollama (local) → [fail] → Rule-based
```

### Circuit Breaker
- Prevents cascading failures
- Auto-recovery after timeout
- Three states: CLOSED → OPEN → HALF_OPEN

### Evaluation Framework
- Decision tracking with human feedback
- Accuracy metrics over time
- Confidence calibration

## Project Structure

```
ai-service/
├── src/ai_service/
│   ├── agents/              # Vertical agents
│   │   ├── sentinel/        # PR compliance
│   │   ├── watchman/        # Night Watchman
│   │   ├── hunter/          # AWS cleanup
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
│   ├── test_redis_memory.py # Memory store tests (14 tests)
│   ├── test_fallback.py     # Circuit breaker tests (14 tests)
│   ├── test_evaluation.py   # Metrics tests (12 tests)
│   ├── test_llm_eval.py     # LLM evaluation tests
│   └── test_llm_eval_quick.py
├── docs/                    # Documentation
│   ├── ARCHITECTURE.md      # System architecture
│   ├── GUIDES.md            # Developer guides
│   └── IMPLEMENTATION_PLAN.md
├── scripts/                 # Utility scripts
└── pyproject.toml
```

## Getting Started

### Prerequisites

- **Neo4j**: `bolt://localhost:7687` (neo4j/echoteam123)
- **Redis**: `redis://localhost:6380`
- **PostgreSQL**: For LangGraph checkpointer
- **Ollama**: With local models (tomng/lfm2.5-instruct:1.2b)

### Start Infrastructure

```bash
# Neo4j
docker run -d --name echoteam-neo4j -p 7687:7687 -p 7474:7474 \
  -e NEO4J_AUTH=neo4j/echoteam123 neo4j:5.14

# Redis
docker run -d --name echoteam-redis -p 6380:6379 redis:7-alpine

# Ollama
docker run -d --name ollama -p 11434:11434 ollama/ollama
docker exec ollama ollama pull tomng/lfm2.5-instruct:1.2b
```

### Run Service

```bash
cd /home/aparna/Desktop/founder_os/ai-service
source .venv/bin/activate
uvicorn ai_service.main:app --reload --port 8000
```

### Running Tests

```bash
cd /home/aparna/Desktop/founder_os/ai-service
source .venv/bin/activate
pytest tests/ -v

# Results: 50+ tests
# - test_redis_memory.py: 14 passed
# - test_fallback.py: 14 passed
# - test_evaluation.py: 12 passed
# - test_llm_eval.py: Real LLM evaluations
```

#### Quick LLM Evaluation Test

```bash
# Single quick test (30 sec, minimal hardware load)
PYTHONPATH=src python tests/test_llm_eval_quick.py

# With specific Ollama model
OLLAMA_MODEL=tomng/lfm2.5-instruct:1.2b PYTHONPATH=src python tests/test_llm_eval_quick.py
```

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/v1/webhook/github` | POST | Handle GitHub PR events |
| `/process_event` | POST | Route events to agents |
| `/generate_analytics` | POST | Query analytics data |
| `/feedback` | POST | Record human feedback |
| `/health` | GET | Service health check |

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

## Compliance Rules (Sentinel)

| Rule | Condition | Decision |
|------|-----------|----------|
| Linear Issue | No issue linked | BLOCK |
| Issue State | Not IN_PROGRESS/REVIEW | WARN |
| Friday Deploy | After 3PM Friday | BLOCK |
| Valid PR | All checks pass | PASS |

## Documentation

- **[ARCHITECTURE.md](docs/ARCHITECTURE.md)**: System architecture overview
- **[GUIDES.md](docs/GUIDES.md)**: Developer guides and tutorials
- **[IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md)**: Implementation history

## License

MIT
