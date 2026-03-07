# Phase 12 — Agent Development
# NOTE: This is medresearch-agent service.
# RAGAgent and KGAgent call medresearch-rag via HTTP — they do NOT
# import from pipeline/ or touch Qdrant/Neo4j directly.

## 12.1 agents/llm_client.py
OllamaLLMClient class. Module-level singleton via get_llm_client().
Constructor: settings. Single httpx.AsyncClient(timeout=LLM_TIMEOUT) — connection pooling.
Method chat(system: str, user: str, model: Optional[str]=None, temperature: Optional[float]=None) → str:
  POST {ollama_base_url}/api/chat
  Body: {"model": model or settings.ollama_llm_model,
    "messages": [{"role":"system","content":system},{"role":"user","content":user}],
    "stream": false, "options": {"temperature": temperature or 0.1}}.
  Extract response["message"]["content"].
  Retry: @llm_retry decorator from utils/retry.py.
  Log: model, prompt_hash (SHA256 first 50 chars of system+user), latency_ms, response_length.

## 12.2 agents/rag_service_client.py
HTTP client for medresearch-rag service. Used by RAGAgent and KGAgent.
RagServiceClient class. Constructor: settings.
  base_url: settings.rag_service_url (e.g. http://localhost:8001).
  client: httpx.AsyncClient(base_url=base_url, timeout=settings.rag_service_timeout).
  Circuit breaker: get_circuit_breaker("rag_service").

RetrieveRequest (Pydantic v2): query (str), filters (Optional[dict]=None),
  top_k (int=TOP_K_RERANK), alpha (float=0.5).
RetrieveResponse (Pydantic v2): results (list[RetrievalResult]), latency_ms (int).
  RetrievalResult (simplified — only what agent needs):
  chunk_id (str), text (str), score (float), metadata (dict), source (str).

KGQueryRequest (Pydantic v2): question (str).
KGQueryResponse (Pydantic v2): result_text (str), latency_ms (int), success (bool).

Methods (all async):
  retrieve(request: RetrieveRequest) → RetrieveResponse:
    await circuit_breaker.call(self._post, "/retrieve", request.model_dump()).
    @external_api_retry. On httpx.ConnectError → raise RagServiceUnavailableError.
  kg_query(request: KGQueryRequest) → KGQueryResponse:
    await circuit_breaker.call(self._post, "/kg/query", request.model_dump()).
    @external_api_retry.
  health_check() → bool: GET /health → True if 200. No retry, no circuit breaker.
  _post(path: str, body: dict) → dict: httpx POST, raise on non-2xx.

RagServiceUnavailableError(Exception): custom exception.

## 12.3 agents/base_agent.py
AgentResult (Pydantic v2): agent_name (str), query (str), result (str),
  sources (list[str]), latency_ms (int), prompt_version (str),
  prompt_hash (str), error (Optional[str]=None), success (bool=True).
BaseAgent(ABC). Constructor: settings, prompt_loader, llm_client, langfuse_client.
  _logger = get_logger(self.__class__.__name__).
Abstract method: run(query: str, **kwargs) → AgentResult.
Protected methods:
  _call_llm(system: str, user: str) → str: delegates to llm_client.chat().
    On failure: raise with agent_name context in message.
  _log_result(result: AgentResult) → None: log all fields at INFO.
  _record_latency(start_time: float) → int: int((time.time()-start_time)*1000).

## 12.4 agents/rag_agent.py
RAGAgent(BaseAgent). Constructor: adds rag_service_client (RagServiceClient).
# No pipeline imports. All retrieval via HTTP to medresearch-rag.
run(query: str, filters: Optional[dict]=None) → AgentResult:
  start = time.time().
  Step 1: prompt_loader.load("rag_agent") → config + hash.
  Step 2: rag_service_client.retrieve(RetrieveRequest(query=query, filters=filters)).
    On RagServiceUnavailableError → AgentResult(success=False, error="RAG service unavailable").
  Step 3: Format context from results as numbered list:
    "[{i}] {text[:400]} (score: {score:.3f})" per result.
    Truncate total to MAX_CONTEXT_TOKENS via tiktoken.
  Step 4: prompt_loader.render(config, query=query, context=context) → {system, user}.
  Step 5: _call_llm(system, user) → response.
  Step 6: Return AgentResult(agent_name="rag_agent",
    sources=[r.chunk_id for r in results],
    prompt_version=config.version, prompt_hash=hash, success=True).
  On any exception: AgentResult(success=False, error=str(e), result="").

## 12.5 agents/kg_agent.py
KGAgent(BaseAgent). Constructor: adds rag_service_client (RagServiceClient).
# No neo4j imports. Graph queries via HTTP to medresearch-rag.
run(query: str) → AgentResult:
  start = time.time().
  Step 1: prompt_loader.load("kg_agent") → config + hash.
  Step 2: rag_service_client.kg_query(KGQueryRequest(question=query)) → KGQueryResponse.
    On RagServiceUnavailableError → AgentResult(success=False, error="RAG service unavailable").
    On KGQueryResponse.success=False → AgentResult(success=False, error="KG query failed").
  Step 3: render kg_agent prompt to summarise graph result in natural language.
    render(config, question=query, graph_result=KGQueryResponse.result_text).
  Step 4: _call_llm → summary response.
  Return AgentResult(agent_name="kg_agent", sources=["neo4j_kg"],
    prompt_version=config.version, prompt_hash=hash).
  On exception: AgentResult(success=False, error=str(e)).

## 12.6 agents/live_api_agent.py
LiveAPIAgent(BaseAgent). Calls external APIs directly — no RAG service dependency.
httpx.AsyncClient(timeout=EXTERNAL_API_TIMEOUT).
_fetch_pubmed(query: str) → list[dict]: esearch top 5 recent PMIDs → efetch.
  Return: [{pmid, title, abstract_snippet (200 chars), year}].
  Circuit breaker: get_circuit_breaker("pubmed_api"). @external_api_retry.
_fetch_trials(condition: str) → list[dict]: ClinicalTrials v2, RECRUITING, pageSize=10.
  Return: [{nct_id, brief_title, phase, enrollment, country}].
  Circuit breaker: get_circuit_breaker("clinicaltrials_api"). @external_api_retry.
_fetch_fda(drug_name: str) → list[dict]: OpenFDA adverse events limit=5.
  URL: https://api.fda.gov/drug/event.json?search=patient.drug.medicinalproduct:"{drug}"&limit=5.
  Return: [{reaction_term, count}].
  Circuit breaker: get_circuit_breaker("openfda_api"). @external_api_retry.
_detect_entities(query: str) → dict[str, Optional[str]]:
  condition: first DISEASE_CATEGORIES keyword found in query.lower().
  drug: capitalised word adjacent to "drug"|"medication"|"treatment"|"therapy".
  Return {"condition": str|None, "drug": str|None}.
run(query: str) → AgentResult:
  entities = _detect_entities(query).
  Build tasks: always _fetch_pubmed(query).
    If entities["condition"]: add _fetch_trials(condition).
    If entities["drug"]: add _fetch_fda(drug).
  asyncio.gather(*tasks, return_exceptions=True).
  Skip exceptions, log warning per failed tool.
  Compile api_results with source label headers.
  render(config, query=query, api_results=api_results). _call_llm → response.
  Return AgentResult(sources=["pubmed_api","clinicaltrials_api","openfda_api"]).

## 12.7 agents/orchestrator.py
OrchestratorResult (Pydantic v2): query (str), final_answer (str),
  agent_results (list[AgentResult]), agents_used (list[str]),
  total_latency_ms (int), success (bool), partial_failure (bool).
OrchestratorAgent(BaseAgent). Constructor: adds rag_agent, kg_agent, live_api_agent.
_select_agents(query: str) → list[str]:
  Always include "rag".
  Append "live_api" if: "trial","recruiting","clinical","study","current","latest","recent" in query.lower().
  Append "kg" if: "related","connected","linked","interaction","network" in query.lower().
  If word count > 10: return ["rag","kg","live_api"].
  Return list(set(selected)).
run(query: str) → OrchestratorResult:
  start = time.time().
  selected = _select_agents(query).
  tasks = [agent_map[name].run(query) for name in selected].
  results = await asyncio.gather(*tasks, return_exceptions=True).
  Normalise exceptions → AgentResult(success=False, error=str(e), agent_name=name).
  succeeded = [r for r in agent_results if r.success].
  If not succeeded: return OrchestratorResult(success=False).
  partial_failure = len(succeeded) < len(selected).
  agent_results_str = join succeeded results with agent name headers.
  render(config, query=query, agent_results=agent_results_str). _call_llm → final_answer.
  Return OrchestratorResult(success=True, partial_failure=partial_failure).

## Validation: scripts/validate_phase12.py
Unit tests (mock rag_service_client + llm_client):
  test_rag_agent_calls_retrieve: assert RagServiceClient.retrieve called with correct query.
  test_rag_agent_service_unavailable: mock raises RagServiceUnavailableError → success=False.
  test_kg_agent_calls_kg_query: assert RagServiceClient.kg_query called.
  test_kg_agent_failure: KGQueryResponse(success=False) → AgentResult(success=False).
  test_live_api_partial: pubmed OK + trials raises → result returned with pubmed data only.
  test_orchestrator_parallel: asyncio.gather called once with all tasks.
  test_orchestrator_all_fail: all fail → success=False.
  test_orchestrator_partial: one fails → partial_failure=True, success=True.
Integration test (requires both services running):
  Prerequisite note: "Ensure medresearch-rag is running on port 8001".
  OrchestratorAgent.run("What treats Type 2 Diabetes?") → OrchestratorResult.
  Assert: success=True, final_answer len > 20, agents_used not empty.
  Assert: all AgentResult.prompt_version non-empty.
