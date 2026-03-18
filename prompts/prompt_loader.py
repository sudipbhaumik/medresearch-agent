"""
prompts/prompt_loader.py
------------------------
Loads and renders versioned prompt YAML files.
All prompts are validated via PromptConfig (Pydantic v2) and cached
in-process to avoid repeated disk I/O.
"""

import hashlib
from pathlib import Path
from typing import Optional

import tiktoken
import yaml
from pydantic import BaseModel, Field

from config.constants import MAX_CONTEXT_TOKENS, PROMPT_DIR
from observability.logger import get_logger

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class TokenLimitError(Exception):
    """Raised when a rendered prompt exceeds the maximum allowed token count."""


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------


class PromptConfig(BaseModel):
    """Validated representation of a prompt YAML file."""

    version: str
    agent: str
    model: str
    temperature: float
    max_tokens: int
    system: str
    user_template: str
    variables: list[str]
    changelog: str
    created_at: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


# ---------------------------------------------------------------------------
# Loader
# ---------------------------------------------------------------------------


class PromptLoader:
    """Load, cache, and render versioned prompt configs."""

    _cache: dict[str, PromptConfig] = {}  # class-level shared cache

    # Reuse a single tiktoken encoding instance (thread-safe after init).
    _encoding = tiktoken.get_encoding("cl100k_base")

    def load(
        self,
        agent_name: str,
        version: Optional[str] = None,
    ) -> PromptConfig:
        """
        Load a PromptConfig for the given agent and optional version.

        If version is None, the value is read from settings
        (e.g. ``prompt_version_rag_agent``). Falls back to ``v1.yaml``
        if the requested version file does not exist.

        Args:
            agent_name: Canonical agent name (e.g. ``"rag_agent"``).
            version: Prompt version string (e.g. ``"v1"``). Optional.

        Returns:
            Validated PromptConfig.

        Raises:
            FileNotFoundError: If neither the requested version nor v1 exists.
        """
        if version is None:
            try:
                from config.settings import get_settings
                settings = get_settings()
                version = getattr(settings, f"prompt_version_{agent_name}", "v1")
            except Exception:
                version = "v1"

        cache_key = f"{agent_name}:{version}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        prompt_path = Path(PROMPT_DIR) / agent_name / f"{version}.yaml"

        if not prompt_path.exists():
            fallback_path = Path(PROMPT_DIR) / agent_name / "v1.yaml"
            logger.warning(
                "Prompt version not found, falling back to v1",
                extra={
                    "agent": agent_name,
                    "requested_version": version,
                    "fallback": str(fallback_path),
                },
            )
            if not fallback_path.exists():
                raise FileNotFoundError(
                    f"No prompt file found for agent '{agent_name}' "
                    f"(tried {prompt_path} and {fallback_path})"
                )
            prompt_path = fallback_path
            version = "v1"
            cache_key = f"{agent_name}:{version}"
            # Return cached fallback if already loaded.
            if cache_key in self._cache:
                return self._cache[cache_key]

        raw = yaml.safe_load(prompt_path.read_text(encoding="utf-8"))
        config = PromptConfig(**raw)

        self._cache[cache_key] = config
        logger.info(
            "Prompt loaded",
            extra={"agent": agent_name, "version": version, "path": str(prompt_path)},
        )
        return config

    def render(self, config: PromptConfig, **kwargs: object) -> dict[str, str]:
        """
        Render a prompt config into concrete system/user strings.

        Args:
            config: A validated PromptConfig.
            **kwargs: Values for every variable declared in config.variables.

        Returns:
            ``{"system": <system_prompt>, "user": <user_message>}``

        Raises:
            ValueError: If any required variable is missing from kwargs.
            TokenLimitError: If the combined prompt exceeds MAX_CONTEXT_TOKENS.
        """
        missing = [v for v in config.variables if v not in kwargs]
        if missing:
            raise ValueError(
                f"Missing required prompt variables for agent '{config.agent}': {missing}"
            )

        user = config.user_template.format_map(kwargs)

        token_count = len(
            self._encoding.encode(config.system + user)
        )
        if token_count > MAX_CONTEXT_TOKENS:
            raise TokenLimitError(
                f"Prompt exceeds {MAX_CONTEXT_TOKENS} tokens: {token_count}"
            )

        return {"system": config.system, "user": user}

    @staticmethod
    def get_prompt_hash(config: PromptConfig) -> str:
        """
        Return a 16-character hex digest of the system + user_template content.

        Stable across runs; useful for cache keys and experiment tracking.
        """
        content = config.system + config.user_template
        return hashlib.sha256(content.encode()).hexdigest()[:16]
