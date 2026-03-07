# Phase 17 — API Layer (medresearch-agent service)
# This is the user-facing service on port 8000.
# It calls medresearch-rag on port 8001 — never touches Qdrant/Neo4j directly.

## 17.1 api/schemas.py
All Pydantic v2 models.
QueryRequest: query (str, min_length=3, max_length=500),
  filters (Optional[dict]=None), use_cache (bool=True).
SourceRef: source_id (str), source_type (Literal["rag","kg","api"]),
  snippet (str, max_length=200).
QueryResponse: query (str), answer (str), sources (list[SourceRef]),
  agents_used (list[str]), latency_ms (int), cache_hit (bool),
  partial_failure (bool), correlation_id (str), prompt_versions (dict[str,str]).
ServiceStatus: healthy (bool), latency_ms (Optional[int]=None), error (Optional[str]=None).
HealthResponse: status (Literal["healthy","degraded","unhealthy"]),
  services (dict[str, ServiceStatus]), timestamp (datetime).
ErrorResponse: error_code (str), message (str), correlation_id (str).

## 17.2 api/dependencies.py
All singletons initialised ONCE in lifespan, stored on app.state.
FastAPI Depends functions:
  get_orchestrator(request) → OrchestratorAgent: request.app.state.orchestrator.
  get_cache_manager(request) → CacheManager: request.app.state.cache_manager.
  get_guardrail_manager(request) → GuardrailManager: request.app.state.guardrail_manager.
  get_langfuse(request) → LangfuseClient: request.app.state.langfuse.

@asynccontextmanager lifespan(app):
  Startup:
    llm_client = OllamaLLMClient(settings).
    rag_service_client = RagServiceClient(settings).
    Verify RAG service reachable: rag_service_client.health_check() → if False log WARNING
      (do not crash — RAG may come up later, circuit breaker handles retries).
    prompt_loader = PromptLoader().
    langfuse = get_langfuse_client().
    Build agents: RAGAgent(settings, prompt_loader, llm_client, langfuse, rag_service_client).
      KGAgent(settings, prompt_loader, llm_client, langfuse, rag_service_client).
      LiveAPIAgent(settings, prompt_loader, llm_client, langfuse).
      OrchestratorAgent(settings, prompt_loader, llm_client, langfuse, rag_agent, kg_agent, live_api_agent).
    redis_client = get_redis_client().
    cache_manager = CacheManager(ExactCache(redis_client), SemanticCache(redis_client, OllamaEmbedder(settings))).
    guardrail_manager = GuardrailManager(InputGuardrails(), OutputGuardrails()).
    Store all on app.state.
    Log "medresearch-agent started. RAG service: {settings.rag_service_url}".
  Shutdown:
    langfuse.flush(). redis_client close. llm_client close. rag_service_client close.
    Log "medresearch-agent shutdown complete".

## 17.3 api/routes/query.py
Router: APIRouter(prefix="/query", tags=["query"]).
POST / → QueryResponse. Dependencies injected via Depends.
Flow:
  1. set_correlation_id from middleware (already set by CorrelationMiddleware).
  2. guardrail_manager.process_input(request.query) → if blocked: raise HTTPException(400).
  3. if use_cache: cache_manager.get(query) → if hit: return QueryResponse(cache_hit=True) early.
  4. orchestrator.run(query, filters) → OrchestratorResult.
  5. guardrail_manager.process_output(result.final_answer, source_texts=[]).
     If blocked: final_answer = GUARDRAIL_BLOCKED_RESPONSE.
     If sanitised: use sanitised_text.
  6. cache_manager.set(query, result).
  7. REQUEST_LATENCY.labels("/query","POST").observe(elapsed).
  8. Build QueryResponse:
     sources = [SourceRef(source_id=s, source_type=infer_source_type(s), snippet="")
       for r in result.agent_results for s in r.sources][:10].
     infer_source_type: "neo4j_kg"→"kg", "pubmed_api|clinicaltrials_api|openfda_api"→"api", else→"rag".
     prompt_versions = {r.agent_name: r.prompt_version for r in result.agent_results}.

## 17.4 api/routes/health.py
Router: APIRouter(prefix="/health", tags=["health"]).
GET / → HealthResponse.
Check concurrently (asyncio.gather, 3s timeout each):
  rag_service: rag_service_client.health_check() → ServiceStatus.
  redis: redis_client.ping() → ServiceStatus.
  ollama: GET http://localhost:11434/api/tags → ServiceStatus.
Note: NO direct Qdrant/Neo4j checks — those are medresearch-rag's responsibility.
  If you need rag infra health: proxy through rag_service /health response.
overall: "healthy" all pass, "degraded" some fail, "unhealthy" all fail.
HTTP: 200 for healthy/degraded, 503 for unhealthy.

## 17.5 api/routes/admin.py
Router: APIRouter(prefix="/admin", tags=["admin"]).
verify_admin_key dependency: X-Admin-Key header must match settings.admin_key → 401 if not.
DELETE /cache → {invalidated: bool, query_hash: str}. Requires admin key.
GET /cache/stats → cache_manager.cache_stats(). Requires admin key.

## 17.6 api/main.py
app = FastAPI(title="MedResearch Agent", version="1.0.0", lifespan=lifespan).
Middlewares (order matters — last added runs first):
  app.add_middleware(IdempotencyMiddleware).
  app.add_middleware(CorrelationMiddleware).
Rate limiting: slowapi Limiter(key_func=get_remote_address).
  app.state.limiter = limiter. Add SlowAPIMiddleware.
  Decorate POST /query with: @limiter.limit("30/minute").
Include routers: query_router, health_router, admin_router.
Mount Prometheus: app.mount("/metrics", make_asgi_app()).
Exception handlers:
  Generic 500: JSONResponse with ErrorResponse(error_code="INTERNAL_ERROR", correlation_id=get_correlation_id()).
  RequestValidationError 422: JSONResponse with ErrorResponse(error_code="VALIDATION_ERROR").

## 17.7 New settings required in config/settings.py
Add to medresearch-agent settings:
  rag_service_url: str = Field(default="http://localhost:8001")
  rag_service_timeout: int = Field(default=15)
  admin_key: str = Field(default="changeme")
Add to .env.example:
  RAG_SERVICE_URL=http://localhost:8001
  RAG_SERVICE_TIMEOUT=15
  ADMIN_KEY=your_admin_key_here

## Validation: scripts/validate_phase17.py
Prerequisites: medresearch-rag running on port 8001, medresearch-agent running on 8000.
Start agent: subprocess.Popen(["uvicorn","api.main:app","--port","8000"]).
Poll GET /health until 200 (timeout 30s).
Use httpx.AsyncClient(base_url="http://localhost:8000").
Tests:
  GET /health → 200, services dict has "rag_service", "redis", "ollama" keys.
  GET /health with rag service down → status="degraded" not 503.
  POST /query valid → 200, QueryResponse all fields populated, latency_ms > 0.
  POST /query off-topic → 400, blocked_by in response detail.
  POST /query same query twice → second response cache_hit=True.
  POST /query with X-Idempotency-Key same value twice → identical responses.
  POST /query 35 times rapidly → at least 5 return 429.
  GET /metrics → 200, "medresearch_" metrics present.
  All responses have X-Correlation-ID header.
  DELETE /admin/cache without X-Admin-Key → 401.
Teardown: kill subprocess.
