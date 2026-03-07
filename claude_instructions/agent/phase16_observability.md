# Phase 16 — Observability

## 16.1 observability/langfuse_client.py
NoopSpan / NoopTrace classes: all methods are no-ops returning self or None.
LangfuseClient class. Constructor: settings.
  If settings.langfuse_public_key and settings.langfuse_secret_key non-empty:
    Import langfuse. self._client = langfuse.Langfuse(public_key=..., secret_key=..., host=...).
    self._enabled = True.
  Else: self._enabled = False. Log WARNING "Langfuse not configured — using noop client".
All methods: if not _enabled → return NoopTrace/NoopSpan. No-op. Never raise.
Methods (all wrapped in try/except — Langfuse failures MUST NOT crash pipeline):
  create_trace(name: str, query: str, metadata: dict) → trace:
    self._client.trace(name=name, input=query[:200], metadata=metadata).
  create_span(trace, name: str, input_data: dict) → span:
    trace.span(name=name, input=str(input_data)[:500]).
  end_span(span, output: str, metadata: dict) → None:
    span.end(output=output[:500], metadata=metadata).
  log_generation(trace, name: str, prompt_hash: str, response: str, model: str, input_tokens: int, output_tokens: int, latency_ms: int) → None:
    trace.generation(name=name, model=model, prompt={"hash":prompt_hash}, completion=response[:300], usage={"input":input_tokens,"output":output_tokens}, metadata={"latency_ms":latency_ms}).
  flush() → None: if _enabled: self._client.flush().
Singleton: module-level get_langfuse_client() with lru_cache.

## 16.2 observability/metrics.py
All metrics as module-level constants (prometheus_client).
from prometheus_client import Counter, Histogram, Gauge, REGISTRY.
REQUEST_LATENCY = Histogram("medresearch_request_latency_seconds", "Request latency", ["endpoint","method"], buckets=[.1,.25,.5,1,2.5,5,10]).
CACHE_HITS = Counter("medresearch_cache_hits_total", "Cache hits", ["cache_type"]).
CACHE_MISSES = Counter("medresearch_cache_misses_total", "Cache misses").
AGENT_ERRORS = Counter("medresearch_agent_errors_total", "Agent errors", ["agent_name","error_type"]).
AGENT_LATENCY = Histogram("medresearch_agent_latency_seconds", "Agent latency", ["agent_name"]).
LLM_TOKEN_USAGE = Counter("medresearch_llm_tokens_total", "LLM token usage", ["model","token_type"]).
RETRIEVAL_SCORE = Histogram("medresearch_retrieval_score", "Retrieval scores", ["retrieval_type"], buckets=[.1,.2,.3,.4,.5,.6,.7,.8,.9,1.0]).
GUARDRAIL_BLOCKS = Counter("medresearch_guardrail_blocks_total", "Guardrail blocks", ["guard_name"]).
CIRCUIT_BREAKER_STATE = Gauge("medresearch_circuit_breaker_state", "Circuit breaker state (0=closed,1=open,2=half_open)", ["service"]).
Helper: record_agent_latency(agent_name: str, latency_seconds: float) → None: AGENT_LATENCY.labels(agent_name).observe(latency_seconds).

## 16.3 Integrate Tracing Into Agents (update existing files)
Update agents/base_agent.py:
  Constructor: add langfuse_client param.
  _call_llm: estimate tokens (len(system+user)//4 for input, len(response)//4 for output).
    After LLM call: langfuse_client.log_generation(trace, name=agent_name+"_llm", prompt_hash, response, model, input_tokens, output_tokens, latency_ms).
    LLM_TOKEN_USAGE.labels(model,"input").inc(input_tokens).
    LLM_TOKEN_USAGE.labels(model,"output").inc(output_tokens).
  On agent error: AGENT_ERRORS.labels(agent_name, type(e).__name__).inc().

Update agents/orchestrator.py:
  run(): create trace at start.
    For each agent run: create_span before, end_span after.
    End trace with final_answer.
    AGENT_LATENCY.labels("orchestrator").observe(total_latency_ms/1000).

Update cache/cache_manager.py:
  On exact hit: CACHE_HITS.labels("exact").inc().
  On semantic hit: CACHE_HITS.labels("semantic").inc().
  On miss: CACHE_MISSES.inc().

Update guardrails/guardrail_manager.py:
  On block: GUARDRAIL_BLOCKS.labels(guard_name).inc().

Update utils/circuit_breaker.py:
  On state change: CIRCUIT_BREAKER_STATE.labels(service_name).set(state.value).

## Validation: scripts/validate_phase16.py
- Start FastAPI app (subprocess). Wait for /health.
- GET /metrics → assert status 200, content-type text/plain.
- Send one /query request.
- GET /metrics again → assert medresearch_request_latency_seconds_count >= 1.
- Send same query twice → GET /metrics → assert medresearch_cache_hits_total{cache_type="exact"} >= 1.
- Assert medresearch_agent_latency_seconds_count > 0 after query.
- Trigger guardrail block (send off-topic query) → assert medresearch_guardrail_blocks_total > 0.
- Langfuse test: if settings.langfuse_public_key set → run query, print "Check Langfuse at {host}".
  If not set → run query, assert no exception raised (noop works).
- Correlation ID test: send request, capture log output (redirect to file), assert all log lines for that request share same correlation_id.
Unit tests in tests/unit/test_metrics.py:
  test_metrics_importable: from observability.metrics import CACHE_HITS — no error.
  test_langfuse_noop: LangfuseClient with empty keys → all methods callable, no exception.
