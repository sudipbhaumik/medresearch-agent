# Phase 11 — Prompt Versioning System

## 11.1 Prompt YAML Files
Create all 4 prompt files. Schema (all fields required):
  version, agent, model, temperature (float), max_tokens (int),
  system (str), user_template (str — uses {variable} placeholders),
  variables (list[str]), changelog (str), created_at (str YYYY-MM-DD).

prompts/orchestrator/v1.yaml:
  model: llama3.1:8b, temperature: 0.1, max_tokens: 1000
  system: "You are a medical research orchestrator. Analyse the query and synthesise
    answers from multiple sources: (1) medical literature database, (2) knowledge graph
    of diseases/drugs/trials, (3) live research APIs. Be precise and factual.
    Always cite which source provided each piece of information.
    Never give personal medical advice or treatment recommendations."
  user_template: "Query: {query}\n\nAgent Results:\n{agent_results}\n\nSynthesise a
    comprehensive answer. Cite each source."
  variables: [query, agent_results]

prompts/rag_agent/v1.yaml:
  model: llama3.1:8b, temperature: 0.1, max_tokens: 800
  system: "You are a medical literature specialist. Answer questions strictly using
    the provided research context. If context is insufficient, state this explicitly.
    Never fabricate citations, statistics, or findings not in the context."
  user_template: "Query: {query}\n\nResearch Context:\n{context}\n\nAnswer based
    only on the provided context. Include paper references where relevant."
  variables: [query, context]

prompts/kg_agent/v1.yaml:
  model: llama3.1:8b, temperature: 0.0, max_tokens: 200
  system: "You are a Neo4j Cypher query generator for a medical knowledge graph.
    Convert questions to valid Cypher. Return ONLY the Cypher query, nothing else.
    Available nodes: Disease(name), Drug(generic_name), Symptom(name), Trial(nct_id, status, phase_numeric), Paper(pmid, pub_year).
    Available relationships: TREATS, CAUSES, INVESTIGATES, TESTS, REFERENCES_DISEASE, REFERENCES_DRUG."
  user_template: "Generate Cypher for: {question}"
  variables: [question]

prompts/live_api_agent/v1.yaml:
  model: llama3.1:8b, temperature: 0.1, max_tokens: 600
  system: "You are a medical data summariser. Summarise live API results concisely.
    Highlight: recency, relevance to query, key statistics or findings.
    Do not add information beyond what is provided."
  user_template: "Query: {query}\n\nLive API Data:\n{api_results}\n\nSummarise the most relevant findings."
  variables: [query, api_results]

## 11.2 prompts/prompt_loader.py
PromptConfig (Pydantic v2): version, agent, model, temperature, max_tokens,
  system, user_template, variables (list[str]), changelog, created_at.
TokenLimitError(Exception): custom exception.
PromptLoader class.
  _cache: dict = {} (class-level, shared).
  load(agent_name: str, version: Optional[str]=None) → PromptConfig:
    version = version or getattr(get_settings(), f"prompt_version_{agent_name}").
    path = Path(PROMPT_DIR) / agent_name / f"{version}.yaml".
    If not exists → try "v1.yaml" as fallback. Log warning if fallback used.
    Check _cache key f"{agent_name}:{version}" → return cached if exists.
    yaml.safe_load() → validate via PromptConfig(**data). Cache. Return.
  render(config: PromptConfig, **kwargs) → dict[str, str]:
    Validate all config.variables present in kwargs. Raise ValueError if missing.
    user = config.user_template.format_map(kwargs).
    token_count = len(tiktoken.get_encoding("cl100k_base").encode(config.system + user)).
    If token_count > MAX_CONTEXT_TOKENS: raise TokenLimitError(f"Prompt exceeds {MAX_CONTEXT_TOKENS} tokens: {token_count}").
    Return {"system": config.system, "user": user}.
  get_prompt_hash(config: PromptConfig) → str:
    hashlib.sha256((config.system + config.user_template).encode()).hexdigest()[:16].

## 11.3 prompts/prompt_regression_runner.py
REGRESSION_QUERIES dict: {agent_name: [list of 5 test queries]}.
run_regression(agent_name: str, version_a: str, version_b: str, llm_client) → dict:
  For each query: render with version_a, call LLM, render with version_b, call LLM.
  Compare: response_length, no_advice_score (count MEDICAL_ADVICE_PATTERNS matches — 0 = good).
  Return {agent_name, version_a, version_b, results: [{query, len_a, len_b, advice_a, advice_b}]}.
  Save to data/processed/prompt_regression_{agent}_{va}_vs_{vb}.json.

## Validation: scripts/validate_phase11.py
- All 4 yaml files exist and parse as valid YAML.
- PromptLoader.load() succeeds for all 4 agents.
- Assert PromptConfig fields populated correctly (spot check system prompt non-empty).
- render() with correct variables → returns dict with "system" and "user" keys.
- render() missing variable → raises ValueError.
- render() with 5000-word kwargs → raises TokenLimitError.
- Caching: time first load vs second load — second must be faster.
- get_prompt_hash: same config twice → same hash. Mutate system → different hash.
- Version fallback: load(agent_name="orchestrator", version="v99") → loads v1 without crash.
