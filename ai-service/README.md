# ExecOps AI Service

AI-powered internal operating system for SaaS founders. Core of EchoTeam platform.

## Agents

| Agent | Purpose | Status |
|-------|---------|--------|
| **Sentinel** | PR compliance & deployment policies | Done |
| **Watchman** | Auto-shutdown staging when offline | Done |
| **Hunter** | Find & cleanup unattached AWS resources | Done |
| **Guard** | Revoke access on team departure | Done |
| **CFO** | Budget analysis & invoice approval | Done |
| **CTO** | Code review & tech debt analysis | Done |

### Sentinel: PR Compliance Agent

Enforces deployment compliance by analyzing PRs against SOP policies:

- **Linear-GitHub Integration**: Links PRs to Linear issues
- **SOP Compliance**: Validates against deployment policies
- **Risk Scoring**: Calculates risk from graph context (Neo4j)
- **LLM-Powered**: Uses local Ollama models for decisions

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

## Architecture

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│   GitHub    │────▶│  Sentinel   │────▶│    Slack    │
│   Webhook   │     │   LangGraph │     │  Alerts     │
└─────────────┘     └─────────────┘     └─────────────┘
                           │
    ┌──────────────────────┼──────────────────────┐
    │                      │                      │
┌───▼───┐           ┌──────▼──────┐         ┌────▼────┐
│ Neo4j │           │   Watchman  │         │ Hunter  │
│Graph  │           │ AWS Shutdown│         │ Cleanup │
└───────┘           └─────────────┘         └─────────┘
    │                      │
┌───▼───┐           ┌──────▼──────┐
│ Ollama│           │   Guard     │
│  LLM  │           │IAM Revocation
└───────┘           └─────────────┘
```

## Compliance Rules (Sentinel)

| Rule | Condition | Decision |
|------|-----------|----------|
| Linear Issue | No issue linked | BLOCK |
| Issue State | Not IN_PROGRESS/REVIEW | WARN |
| Friday Deploy | After 3PM Friday | BLOCK |
| Valid PR | All checks pass | PASS |

## Project Structure

```
ai-service/
├── src/ai_service/
│   ├── agents/
│   │   ├── sentinel/       # PR compliance
│   │   ├── watchman/       # Night Watchman
│   │   ├── hunter/         # Zombie Hunter
│   │   ├── guard/          # Access Guard
│   │   ├── cfo/            # Budget analysis
│   │   ├── cto/            # Code review
│   │   └── supervisor/     # Multi-agent routing
│   ├── integrations/
│   │   ├── github.py       # GitHub API
│   │   ├── slack.py        # Slack webhooks
│   │   ├── aws.py          # AWS EC2/EBS
│   │   ├── neo4j.py        # Graph database
│   │   └── stripe.py       # Invoice handling
│   ├── memory/
│   │   └── graph.py        # Neo4j GraphService
│   ├── llm/
│   │   └── service.py      # Ollama integration
│   ├── webhooks/
│   │   └── github.py       # PR event handler
│   └── graphs/
│       └── vertical_agents.py  # LangGraph agents
├── tests/
│   ├── test_e2e_api.py     # 23 E2E API tests
│   ├── test_llm_eval.py    # 12 LLM eval tests
│   └── test_llm_eval_quick.py  # Quick LLM smoke test
└── pyproject.toml
```

## Getting Started

### Prerequisites

- **Neo4j**: `bolt://localhost:7687` (neo4j/echoteam123)
- **Redis**: `redis://localhost:6380`
- **PostgreSQL**: For LangGraph checkpointer
- **Ollama**: With local models (granite4:1b-h, lfm2.5-thinking)

### Start Infrastructure

```bash
# Neo4j
docker run -d --name echoteam-neo4j -p 7687:7687 -p 7474:7474 \
  -e NEO4J_AUTH=neo4j/echoteam123 neo4j:5.14

# Redis
docker run -d --name echoteam-redis -p 6380:6379 redis:7-alpine

# Ollama
docker run -d --name ollama -p 11434:11434 ollama/ollama
docker exec ollama ollama pull granite4:1b-h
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

# Results: 400+ passed, 15 skipped
```

#### Quick LLM Evaluation Test

```bash
# Single quick test (30 sec, minimal hardware load)
PYTHONPATH=src python tests/test_llm_eval_quick.py

# With specific Ollama model
OLLAMA_MODEL=granite4:1b-h PYTHONPATH=src python tests/test_llm_eval_quick.py
```

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/v1/webhook/github` | POST | Handle GitHub PR events |
| `/process_event` | POST | Route events to agents |
| `/generate_analytics` | POST | Query analytics data |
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
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=granite4:1b-h
USE_LLM_COMPLIANCE=false

# AWS
AWS_ACCESS_KEY_ID=xxx
AWS_SECRET_ACCESS_KEY=xxx
AWS_REGION=us-east-1
```

## License

MIT
