"""
config/constants.py
-------------------
All project-wide constants. Import from here — never hardcode values inline.
"""

from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
PROMPT_DIR: Path = PROJECT_ROOT / "prompts"
DATA_DIR: Path = PROJECT_ROOT / "data"
PROCESSED_DIR: Path = DATA_DIR / "processed"

# ---------------------------------------------------------------------------
# LLM / Prompt
# ---------------------------------------------------------------------------
DEFAULT_MODEL: str = "llama3.1:8b"
DEFAULT_EMBED_MODEL: str = "nomic-embed-text"
EMBED_DIMENSIONS: int = 768
MAX_CONTEXT_TOKENS: int = 4096  # hard upper bound for prompt token guard

# ---------------------------------------------------------------------------
# Retry
# ---------------------------------------------------------------------------
MAX_RETRIES: int = 3
RETRY_MIN_WAIT: int = 1   # seconds
RETRY_MAX_WAIT: int = 10  # seconds

# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------
CACHE_TTL_SECONDS: int = 3600        # 1 hour default TTL
SEMANTIC_CACHE_THRESHOLD: float = 0.92  # cosine similarity threshold

# ---------------------------------------------------------------------------
# RAG service
# ---------------------------------------------------------------------------
DEFAULT_RAG_SERVICE_URL: str = "http://localhost:8001"
DEFAULT_RAG_SERVICE_TIMEOUT: int = 15

# ---------------------------------------------------------------------------
# Agent names (canonical identifiers)
# ---------------------------------------------------------------------------
AGENT_ORCHESTRATOR: str = "orchestrator"
AGENT_RAG: str = "rag_agent"
AGENT_KG: str = "kg_agent"
AGENT_LIVE_API: str = "live_api_agent"

ALL_AGENTS: list[str] = [AGENT_ORCHESTRATOR, AGENT_RAG, AGENT_KG, AGENT_LIVE_API]

# ---------------------------------------------------------------------------
# Guardrails
# ---------------------------------------------------------------------------
MEDICAL_ADVICE_PATTERNS: list[str] = [
    "you should take",
    "i recommend taking",
    "my recommendation is",
    "consult your doctor",
    "take this medication",
    "dosage for you",
    "prescribe",
    "treat yourself",
]

# ---------------------------------------------------------------------------
# Observability
# ---------------------------------------------------------------------------
PROMETHEUS_PORT: int = 9090
LOG_LEVEL: str = "INFO"
