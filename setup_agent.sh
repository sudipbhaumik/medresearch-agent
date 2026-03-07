#!/bin/bash
# setup_agent.sh
# Run once from medresearch-agent project root BEFORE starting Claude Code.
# Prerequisite: medresearch-rag fully built and running on port 8001.
# Usage: bash setup_agent.sh

set -e

echo "================================================"
echo "  medresearch-agent — Project Setup"
echo "================================================"
echo ""

# Step 1 — Git init
if [ ! -d ".git" ]; then
  git init
  echo "✓ Git initialised"
else
  echo "✓ Git already initialised"
fi

# Step 2 — Directory structure
mkdir -p \
  api/middleware \
  api/routes \
  agents \
  cache \
  guardrails \
  observability \
  prompts/orchestrator \
  prompts/rag_agent \
  prompts/kg_agent \
  prompts/live_api_agent \
  config \
  tests/unit \
  tests/integration \
  docker/prometheus \
  docker/grafana \
  scripts \
  logs \
  utils \
  evaluation \
  claude_instructions/agent

echo "✓ Directories created"

# Step 3 — __init__.py in all Python packages
find . -type d \
  ! -path './.git/*' \
  ! -path './logs/*' \
  ! -path './docker/*' \
  ! -path './scripts/*' \
  ! -path './claude_instructions/*' \
  | xargs -I {} touch {}/__init__.py

echo "✓ __init__.py files created"

# Step 4 — .gitignore
cat > .gitignore << 'EOF'
__pycache__/
*.py[cod]
.venv/
venv/
.env
!.env.example
logs/
*.log
.cache/
.vscode/settings.json
.idea/
.DS_Store
.pytest_cache/
htmlcov/
.coverage
EOF

echo "✓ .gitignore created"

# Step 5 — Prometheus config
cat > docker/prometheus/prometheus.yml << 'EOF'
global:
  scrape_interval: 15s
  evaluation_interval: 15s

scrape_configs:
  - job_name: 'medresearch_agent'
    static_configs:
      - targets: ['host.docker.internal:8000']
EOF

echo "✓ Prometheus config created"

# Step 6 — Check prerequisites
echo ""
echo "Checking prerequisites..."

PYTHON_VERSION=$(python --version 2>&1)
if echo "$PYTHON_VERSION" | grep -q "3.11"; then
  echo "✓ $PYTHON_VERSION"
else
  echo "✗ Python 3.11 required. Found: $PYTHON_VERSION"
  echo "  Fix: pyenv install 3.11.9 && pyenv global 3.11.9"
fi

if command -v poetry &> /dev/null; then
  echo "✓ $(poetry --version)"
else
  echo "✗ Poetry not found"
  echo "  Fix: curl -sSL https://install.python-poetry.org | python3 -"
fi

if command -v docker &> /dev/null; then
  echo "✓ $(docker --version)"
else
  echo "✗ Docker not found — install Docker Desktop"
fi

if command -v ollama &> /dev/null; then
  echo "✓ Ollama found"
  ollama list 2>/dev/null | grep -q "llama3.1:8b" && echo "✓ llama3.1:8b available" || echo "⚠ Run: ollama pull llama3.1:8b"
else
  echo "✗ Ollama not found — install from ollama.ai"
fi

# Check RAG service reachable
echo ""
echo "Checking medresearch-rag service..."
if curl -sf http://localhost:8001/health > /dev/null 2>&1; then
  echo "✓ medresearch-rag reachable on port 8001"
else
  echo "⚠ medresearch-rag NOT reachable on port 8001"
  echo "  Start it before running integration tests in Phase 12"
fi

# Step 7 — Initial git commit
git add -A
git commit -m "chore: initial project structure" 2>/dev/null || true
echo "✓ Initial git commit done"

echo ""
echo "================================================"
echo "  Setup complete. Next steps in order:"
echo "================================================"
echo ""
echo "  1. Copy CLAUDE_AGENT_Root.md → CLAUDE.md (project root)"
echo "  2. Copy phase files          → claude_instructions/agent/"
echo "  3. Copy pyproject.toml       → project root"
echo "  4. Copy utils/retry.py       → utils/"
echo "  5. docker-compose.yml already in project root"
echo "  6. Run: poetry install"
echo "  7. Run: docker-compose up -d  (Redis + Prometheus + Grafana)"
echo "  8. Wait 30s: docker-compose ps (all healthy)"
echo "  9. Sign up at https://cloud.langfuse.com (free tier)"
echo "     Add keys to .env: LANGFUSE_PUBLIC_KEY + LANGFUSE_SECRET_KEY"
echo " 10. Ensure medresearch-rag is running on port 8001"
echo " 11. Open Claude Code in this directory"
echo " 12. Tell Claude Code: Implement phase11_prompts using claude_instructions/agent/phase11_prompts.md"
echo ""
