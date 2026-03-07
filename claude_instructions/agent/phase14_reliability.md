# Phase 14 — Production Reliability

## 14.1 utils/retry.py
Centralised tenacity decorators. Import in all agents + tools.
llm_retry: @retry(stop=stop_after_attempt(MAX_RETRIES), wait=wait_exponential(multiplier=1, min=RETRY_MIN_WAIT, max=RETRY_MAX_WAIT), retry=retry_if_exception_type((httpx.HTTPError, httpx.TimeoutException)), before_sleep=before_sleep_log(logger, logging.WARNING)).
external_api_retry: @retry(stop=stop_after_attempt(MAX_RETRIES), wait=wait_fixed(RETRY_MIN_WAIT), retry=retry_if_exception_type(httpx.HTTPError), before_sleep=before_sleep_log(logger, logging.WARNING)).
vector_db_retry: @retry(stop=stop_after_attempt(2), wait=wait_none(), retry=retry_if_exception_type(Exception)).
Each decorator: before_sleep logs attempt number and exception type at WARNING level.

## 14.2 utils/circuit_breaker.py
CircuitState(Enum): CLOSED, OPEN, HALF_OPEN.
CircuitOpenError(Exception): custom, message includes service name.
CircuitBreaker class.
Constructor: service_name: str, failure_threshold: int=5, recovery_timeout: int=60.
  _state = CLOSED, _failure_count = 0, _last_failure_time: Optional[float] = None.
Method call(func, *args, **kwargs) → Any:
  If OPEN:
    If time.time() - _last_failure_time > recovery_timeout: _state = HALF_OPEN, log transition.
    Else: raise CircuitOpenError(f"Circuit open for {service_name}").
  Try: result = await func(*args, **kwargs).
    If HALF_OPEN: _state = CLOSED, _failure_count = 0, log "Circuit closed".
    Return result.
  Except Exception:
    _failure_count++. _last_failure_time = time.time().
    If _failure_count >= failure_threshold: _state = OPEN. Log state transition.
    If HALF_OPEN: _state = OPEN. Log "Test failed, circuit reopened".
    Re-raise exception.
  property state → CircuitState.
CIRCUIT_BREAKERS dict: module-level singletons.
  "qdrant": CircuitBreaker("qdrant"), "neo4j": CircuitBreaker("neo4j"),
  "pubmed_api": CircuitBreaker("pubmed_api"), "clinicaltrials_api": CircuitBreaker("clinicaltrials_api"), "openfda_api": CircuitBreaker("openfda_api").
get_circuit_breaker(service: str) → CircuitBreaker: return CIRCUIT_BREAKERS[service].

## 14.3 api/middleware/correlation.py
CorrelationMiddleware(BaseHTTPMiddleware).
async dispatch(request, call_next):
  cid = request.headers.get("X-Correlation-ID") or generate_correlation_id().
  set_correlation_id(cid).
  response = await call_next(request).
  response.headers["X-Correlation-ID"] = cid.
  Return response.

## 14.4 api/middleware/idempotency.py
IdempotencyMiddleware(BaseHTTPMiddleware).
Only applies to POST requests to /query endpoint.
async dispatch(request, call_next):
  key = request.headers.get("X-Idempotency-Key").
  If no key → call_next(request) (passthrough).
  Validate key is UUID4 format (uuid.UUID(key, version=4)) → if invalid: return 400 JSONResponse.
  redis_key = f"idempotency:{key}".
  stored = await redis_client.get(redis_key).
  If stored: log idempotency_hit, return Response with stored body+status+headers.
  response = await call_next(request).
  Read response body (stream must be consumed + re-wrapped).
  Store: {body: body_str, status_code: int, content_type: header}.
  redis_client.set(redis_key, json.dumps(stored_data), ttl=IDEMPOTENCY_KEY_TTL).
  Return response.
Note: consuming response body in middleware requires re-wrapping — use starlette Response pattern:
  body = b""; async for chunk in response.body_iterator: body += chunk.
  Re-return Response(content=body, status_code=response.status_code, headers=dict(response.headers)).

## Validation: scripts/validate_phase14.py
Retry tests (mock httpx):
  Mock LLM to fail twice then succeed → assert 3 total calls, returns result.
  Mock external API to always fail → assert 3 calls, raises after max retries.
Circuit breaker tests:
  Trigger 5 failures on breaker → assert state == OPEN.
  Call again → assert CircuitOpenError raised immediately.
  Mock time to advance past recovery_timeout → assert state == HALF_OPEN.
  One success in HALF_OPEN → assert state == CLOSED, failure_count == 0.
Correlation middleware test (use httpx TestClient):
  Request with X-Correlation-ID: my-id → response has X-Correlation-ID: my-id.
  Request without header → response has auto-generated X-Correlation-ID (UUID format).
Idempotency tests:
  POST /query with X-Idempotency-Key: valid-uuid twice → second response identical to first.
  POST /query with X-Idempotency-Key: not-a-uuid → 400 response.
  POST /query without key → processes normally (no idempotency check).
Graceful degradation: run OrchestratorAgent with KGAgent mocked to raise → partial_failure=True, success=True.
