"""
config/settings.py
------------------
Centralised application settings via pydantic-settings.
All values read from environment / .env file — no hardcoded secrets.
"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from config.constants import (
    DEFAULT_MODEL,
    DEFAULT_RAG_SERVICE_URL,
    DEFAULT_RAG_SERVICE_TIMEOUT,
    LOG_LEVEL,
)


class Settings(BaseSettings):
    """Application-wide settings loaded from environment / .env."""

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parent.parent / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ------------------------------------------------------------------
    # Service
    # ------------------------------------------------------------------
    app_name: str = "medresearch-agent"
    app_version: str = "1.0.0"
    debug: bool = False

    # ------------------------------------------------------------------
    # RAG service dependency
    # ------------------------------------------------------------------
    rag_service_url: str = DEFAULT_RAG_SERVICE_URL
    rag_service_timeout: int = DEFAULT_RAG_SERVICE_TIMEOUT

    # ------------------------------------------------------------------
    # LLM (Ollama)
    # ------------------------------------------------------------------
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = DEFAULT_MODEL
    ollama_embed_model: str = "nomic-embed-text"

    # ------------------------------------------------------------------
    # Redis cache
    # ------------------------------------------------------------------
    redis_url: str = "redis://localhost:6379/0"

    # ------------------------------------------------------------------
    # Langfuse observability
    # ------------------------------------------------------------------
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    # ------------------------------------------------------------------
    # Security
    # ------------------------------------------------------------------
    admin_key: str = "change_me_in_env"

    # ------------------------------------------------------------------
    # Logging
    # ------------------------------------------------------------------
    log_level: str = LOG_LEVEL

    # ------------------------------------------------------------------
    # Prompt versions — one per agent, fallback to "v1"
    # ------------------------------------------------------------------
    prompt_version_orchestrator: str = "v1"
    prompt_version_rag_agent: str = "v1"
    prompt_version_kg_agent: str = "v1"
    prompt_version_live_api_agent: str = "v1"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached singleton Settings instance."""
    return Settings()
