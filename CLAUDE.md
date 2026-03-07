# medresearch-agent — Master Index

## What This Service Does
Orchestration + user-facing API service. Owns agents, cache, guardrails.
Calls medresearch-rag on port 8001 via HTTP — never touches Qdrant/Neo4j directly.
Exposes user API on port 8000.

## Stack
Python 3.11, Poetry, FastAPI (port 8000), Redis,
Ollama (llama3.1:8b + nomic-embed-text 768-dim), Langfuse Cloud, Prometheus+Grafana

## Dependency
medresearch-rag must be running on RAG_SERVICE_URL (default: http://localhost:8001)
before this service starts. RAG service health checked at startup.

## Production Rules (Every Phase)
- No hardcoded values — config via config/settings.py (pydantic-settings, .env)
- All constants in config/constants.py
- Structured JSON logs via observability/logger.py — correlation_id every line
- Full type hints + docstrings. Async throughout. Pydantic v2. No bare except:
- All paths via pathlib.Path

## How to Use
Complete medresearch-rag phases 0-10 first.
One sub-phase at a time. Run validation before next sub-phase.
"Implement [sub-phase] using claude_instructions/agent/phaseN_name.md"

## Phase Index
- phase11_prompts.md      → prompt yaml files + loader + regression harness
- phase12_agents.md       → base + RAGAgent + KGAgent (HTTP) + LiveAPI + Orchestrator
- phase13_cache.md        → Redis exact + semantic cache + manager
- phase14_reliability.md  → idempotency + correlation + retry + circuit breaker
- phase15_guardrails.md   → input + output guardrails + manager
- phase16_observability.md→ Langfuse client + Prometheus metrics + agent tracing
- phase17_api.md          → FastAPI user-facing API (port 8000) + middleware
- phase18_evaluation.md   → ground truth + metrics + evaluator + eval runner

## Key Config (add to .env)
RAG_SERVICE_URL=http://localhost:8001
RAG_SERVICE_TIMEOUT=15
ADMIN_KEY=your_admin_key_here
