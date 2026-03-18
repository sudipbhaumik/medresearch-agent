"""
prompts/prompt_regression_runner.py
------------------------------------
Prompt regression harness.
Compares two versions of a prompt for each agent across a fixed set of
test queries and saves results to data/processed/.

Usage (standalone):
    python -m prompts.prompt_regression_runner \
        --agent rag_agent --version_a v1 --version_b v2
"""

import asyncio
import json
from pathlib import Path
from typing import Any, Protocol

from config.constants import (
    AGENT_KG,
    AGENT_LIVE_API,
    AGENT_ORCHESTRATOR,
    AGENT_RAG,
    MEDICAL_ADVICE_PATTERNS,
    PROCESSED_DIR,
)
from observability.logger import get_logger
from prompts.prompt_loader import PromptLoader

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Test queries per agent (5 each)
# ---------------------------------------------------------------------------

REGRESSION_QUERIES: dict[str, list[str]] = {
    AGENT_ORCHESTRATOR: [
        "What are the latest treatments for type 2 diabetes?",
        "How does metformin affect cardiovascular outcomes?",
        "What clinical trials are investigating Alzheimer's disease in 2024?",
        "Summarise recent findings on CRISPR gene therapy for sickle cell disease.",
        "What drugs interact with warfarin and how should dosing be adjusted?",
    ],
    AGENT_RAG: [
        "What does the literature say about statins and dementia risk?",
        "Summarise clinical evidence for GLP-1 agonists in obesity treatment.",
        "Are there any papers on long COVID neurological symptoms?",
        "What is the evidence base for aspirin in primary prevention of CVD?",
        "Describe findings from randomised trials on immunotherapy for lung cancer.",
    ],
    AGENT_KG: [
        "Which drugs treat hypertension?",
        "What diseases does metformin treat?",
        "List trials in Phase 3 for Alzheimer's disease.",
        "What symptoms are caused by type 2 diabetes?",
        "Which papers reference ibuprofen?",
    ],
    AGENT_LIVE_API: [
        "What are the most recent FDA drug approvals?",
        "Show the latest clinical trials for pancreatic cancer.",
        "What new research on COVID-19 vaccines was published this week?",
        "Summarise recent PubMed results on BRCA gene mutations.",
        "Are there any new drug warnings issued in the last month?",
    ],
}

# ---------------------------------------------------------------------------
# Minimal LLM client protocol — keeps runner decoupled from a specific client
# ---------------------------------------------------------------------------


class LLMClient(Protocol):
    """Minimal interface expected by the regression runner."""

    async def generate(self, system: str, user: str) -> str:
        """Send a prompt and return the response text."""
        ...


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _count_advice_patterns(text: str) -> int:
    """Count how many MEDICAL_ADVICE_PATTERNS appear in text (lower-cased)."""
    lowered = text.lower()
    return sum(1 for pattern in MEDICAL_ADVICE_PATTERNS if pattern in lowered)


def _build_kwargs(agent_name: str, query: str) -> dict[str, str]:
    """Build placeholder kwargs for rendering based on the agent's variables."""
    placeholder = f"[test data for: {query}]"
    if agent_name == AGENT_ORCHESTRATOR:
        return {"query": query, "agent_results": placeholder}
    if agent_name == AGENT_RAG:
        return {"query": query, "context": placeholder}
    if agent_name == AGENT_KG:
        return {"question": query}
    if agent_name == AGENT_LIVE_API:
        return {"query": query, "api_results": placeholder}
    return {"query": query}


# ---------------------------------------------------------------------------
# Main regression function
# ---------------------------------------------------------------------------


async def run_regression(
    agent_name: str,
    version_a: str,
    version_b: str,
    llm_client: LLMClient,
) -> dict[str, Any]:
    """
    Compare two prompt versions across all test queries for the given agent.

    Args:
        agent_name: One of the canonical agent names (e.g. ``"rag_agent"``).
        version_a: First prompt version (e.g. ``"v1"``).
        version_b: Second prompt version (e.g. ``"v2"``).
        llm_client: An async LLM client implementing the LLMClient protocol.

    Returns:
        A result dict with keys: agent_name, version_a, version_b, results.
    """
    loader = PromptLoader()
    config_a = loader.load(agent_name, version_a)
    config_b = loader.load(agent_name, version_b)

    queries = REGRESSION_QUERIES.get(agent_name, [])
    results: list[dict[str, Any]] = []

    for query in queries:
        kwargs = _build_kwargs(agent_name, query)

        try:
            rendered_a = loader.render(config_a, **kwargs)
            response_a = await llm_client.generate(
                system=rendered_a["system"], user=rendered_a["user"]
            )
        except Exception as exc:
            logger.warning("Version A call failed", extra={"agent": agent_name, "error": str(exc)})
            response_a = ""

        try:
            rendered_b = loader.render(config_b, **kwargs)
            response_b = await llm_client.generate(
                system=rendered_b["system"], user=rendered_b["user"]
            )
        except Exception as exc:
            logger.warning("Version B call failed", extra={"agent": agent_name, "error": str(exc)})
            response_b = ""

        results.append(
            {
                "query": query,
                "len_a": len(response_a),
                "len_b": len(response_b),
                "advice_a": _count_advice_patterns(response_a),
                "advice_b": _count_advice_patterns(response_b),
            }
        )

    output: dict[str, Any] = {
        "agent_name": agent_name,
        "version_a": version_a,
        "version_b": version_b,
        "results": results,
    }

    # Persist results
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    out_path = PROCESSED_DIR / f"prompt_regression_{agent_name}_{version_a}_vs_{version_b}.json"
    out_path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    logger.info(
        "Regression results saved",
        extra={"agent": agent_name, "path": str(out_path)},
    )

    return output


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Prompt regression runner")
    parser.add_argument("--agent", required=True, help="Agent name")
    parser.add_argument("--version_a", required=True, help="Baseline version")
    parser.add_argument("--version_b", required=True, help="Candidate version")
    args = parser.parse_args()

    # Stub LLM client for dry-run (no real Ollama needed)
    class _StubLLM:
        async def generate(self, system: str, user: str) -> str:
            return f"[stub response to: {user[:60]}]"

    result = asyncio.run(
        run_regression(args.agent, args.version_a, args.version_b, _StubLLM())
    )
    print(json.dumps(result, indent=2))
