"""
scripts/validate_phase11.py
---------------------------
Validation suite for Phase 11 — Prompt Versioning System.

Run from project root:
    python scripts/validate_phase11.py
"""

import sys
import time
from pathlib import Path

import yaml

# Make sure project root is on sys.path when run directly.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.constants import ALL_AGENTS, PROMPT_DIR
from prompts.prompt_loader import PromptConfig, PromptLoader, TokenLimitError

PASS = "\033[92mPASS\033[0m"
FAIL = "\033[91mFAIL\033[0m"
_failures: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  {PASS}  {label}")
    else:
        msg = f"{label}" + (f" — {detail}" if detail else "")
        print(f"  {FAIL}  {msg}")
        _failures.append(msg)


# ---------------------------------------------------------------------------
# 1. YAML files exist and parse
# ---------------------------------------------------------------------------


def test_yaml_files() -> None:
    print("\n[1] YAML files exist and are valid")
    for agent in ALL_AGENTS:
        yaml_path = Path(PROMPT_DIR) / agent / "v1.yaml"
        exists = yaml_path.exists()
        check(f"{agent}/v1.yaml exists", exists, str(yaml_path))
        if exists:
            try:
                data = yaml.safe_load(yaml_path.read_text())
                check(f"{agent}/v1.yaml parses as YAML", isinstance(data, dict))
            except Exception as exc:
                check(f"{agent}/v1.yaml parses as YAML", False, str(exc))


# ---------------------------------------------------------------------------
# 2. PromptLoader.load() for all agents
# ---------------------------------------------------------------------------


def test_loader_load() -> None:
    print("\n[2] PromptLoader.load() succeeds for all agents")
    loader = PromptLoader()
    for agent in ALL_AGENTS:
        try:
            config = loader.load(agent)
            check(f"load({agent})", isinstance(config, PromptConfig))
            check(
                f"  system prompt non-empty for {agent}",
                bool(config.system),
            )
        except Exception as exc:
            check(f"load({agent})", False, str(exc))


# ---------------------------------------------------------------------------
# 3. render() happy path
# ---------------------------------------------------------------------------

_RENDER_KWARGS: dict[str, dict[str, str]] = {
    "orchestrator": {"query": "test query", "agent_results": "result text"},
    "rag_agent": {"query": "test query", "context": "context text"},
    "kg_agent": {"question": "Which drugs treat hypertension?"},
    "live_api_agent": {"query": "test query", "api_results": "api result text"},
}


def test_render_happy() -> None:
    print("\n[3] render() with correct variables returns dict with system + user keys")
    loader = PromptLoader()
    for agent in ALL_AGENTS:
        try:
            config = loader.load(agent)
            rendered = loader.render(config, **_RENDER_KWARGS[agent])
            check(
                f"render({agent}) returns system+user",
                "system" in rendered and "user" in rendered,
            )
        except Exception as exc:
            check(f"render({agent})", False, str(exc))


# ---------------------------------------------------------------------------
# 4. render() missing variable → ValueError
# ---------------------------------------------------------------------------


def test_render_missing_variable() -> None:
    print("\n[4] render() with missing variable raises ValueError")
    loader = PromptLoader()
    config = loader.load("rag_agent")
    try:
        loader.render(config, query="only query")  # missing 'context'
        check("render() missing variable raises ValueError", False, "No exception raised")
    except ValueError:
        check("render() missing variable raises ValueError", True)
    except Exception as exc:
        check("render() missing variable raises ValueError", False, str(exc))


# ---------------------------------------------------------------------------
# 5. render() token limit exceeded → TokenLimitError
# ---------------------------------------------------------------------------


def test_render_token_limit() -> None:
    print("\n[5] render() with huge kwargs raises TokenLimitError")
    loader = PromptLoader()
    config = loader.load("rag_agent")
    huge_context = " ".join(["word"] * 5000)
    try:
        loader.render(config, query="test", context=huge_context)
        check("render() huge input raises TokenLimitError", False, "No exception raised")
    except TokenLimitError:
        check("render() huge input raises TokenLimitError", True)
    except Exception as exc:
        check("render() huge input raises TokenLimitError", False, str(exc))


# ---------------------------------------------------------------------------
# 6. Caching: second load must be faster
# ---------------------------------------------------------------------------


def test_caching() -> None:
    print("\n[6] Caching — second load is faster than first")
    # Use a fresh loader to avoid interference from earlier tests.
    loader = PromptLoader()
    loader._cache.clear()  # type: ignore[attr-defined]

    t0 = time.perf_counter()
    loader.load("orchestrator", "v1")
    first = time.perf_counter() - t0

    t0 = time.perf_counter()
    loader.load("orchestrator", "v1")
    second = time.perf_counter() - t0

    check(
        f"Second load faster than first ({second*1000:.3f}ms < {first*1000:.3f}ms)",
        second < first,
    )


# ---------------------------------------------------------------------------
# 7. get_prompt_hash: deterministic; differs after mutation
# ---------------------------------------------------------------------------


def test_prompt_hash() -> None:
    print("\n[7] get_prompt_hash — deterministic; changes on mutation")
    loader = PromptLoader()
    config = loader.load("rag_agent")

    hash1 = PromptLoader.get_prompt_hash(config)
    hash2 = PromptLoader.get_prompt_hash(config)
    check("Same config → same hash", hash1 == hash2)

    mutated = config.model_copy(update={"system": config.system + " MUTATED"})
    hash3 = PromptLoader.get_prompt_hash(mutated)
    check("Mutated system → different hash", hash1 != hash3)


# ---------------------------------------------------------------------------
# 8. Version fallback: unknown version → loads v1 without crash
# ---------------------------------------------------------------------------


def test_version_fallback() -> None:
    print("\n[8] Version fallback — load(version='v99') falls back to v1")
    loader = PromptLoader()
    try:
        config = loader.load("orchestrator", version="v99")
        check("Fallback to v1 succeeds without crash", isinstance(config, PromptConfig))
        check("Fallback config version is v1", config.version == "v1")
    except Exception as exc:
        check("Fallback to v1 succeeds without crash", False, str(exc))


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    print("=" * 60)
    print("Phase 11 Validation — Prompt Versioning System")
    print("=" * 60)

    test_yaml_files()
    test_loader_load()
    test_render_happy()
    test_render_missing_variable()
    test_render_token_limit()
    test_caching()
    test_prompt_hash()
    test_version_fallback()

    print("\n" + "=" * 60)
    if _failures:
        print(f"RESULT: {len(_failures)} test(s) FAILED")
        for f in _failures:
            print(f"  - {f}")
        sys.exit(1)
    else:
        print("RESULT: All tests PASSED — Phase 11 complete.")
    print("=" * 60)


if __name__ == "__main__":
    main()
