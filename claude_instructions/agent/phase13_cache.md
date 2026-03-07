# Phase 13 — Caching Layer

## 13.1 cache/redis_client.py
RedisClient class. Uses redis.asyncio.
Singleton: module-level _instance, get_redis_client() factory.
Constructor: settings. Create redis.asyncio.Redis(host, port, decode_responses=True) with connection pool (max_connections=10).
All methods async. ALL wrapped in try/except redis.RedisError — log warning, return None/False/empty. NEVER raise from cache layer.
Methods:
  get(key: str) → Optional[str].
  set(key: str, value: str, ttl: int) → bool.
  delete(key: str) → bool.
  exists(key: str) → bool.
  ping() → bool: redis.ping() returns True, except returns False.
  scan_keys(pattern: str) → list[str]: use SCAN iterator, return all matching keys.

## 13.2 cache/exact_cache.py
CachedResponse (Pydantic v2): query_hash: str, response_json: str (serialised OrchestratorResult),
  cached_at: datetime, cache_type: str, hit_count: int=0.
ExactCache class. Constructor: redis_client (RedisClient).
_normalise(query: str) → str: lowercase, strip, re.sub(r'[^\w\s]','',query), collapse spaces.
_key(query: str) → str: f"exact:{hashlib.sha256(normalise(query).encode()).hexdigest()}".
get(query: str) → Optional[OrchestratorResult]:
  raw = await redis_client.get(key).
  If None → return None.
  Parse CachedResponse. Increment hit_count (set updated value back, same TTL).
  Deserialise response_json → OrchestratorResult.
  Log: cache_type="exact_hit", query_hash, hit_count.
  Return OrchestratorResult.
set(query: str, result: OrchestratorResult, cache_type: str="rag") → bool:
  ttl = RAG_CACHE_TTL if cache_type=="rag" else LIVE_API_CACHE_TTL.
  payload = CachedResponse(query_hash=key, response_json=result.model_dump_json(), cached_at=datetime.utcnow(), cache_type=cache_type).
  return await redis_client.set(key, payload.model_dump_json(), ttl=ttl).
invalidate(query: str) → bool: redis_client.delete(key).

## 13.3 cache/semantic_cache.py
SemanticCacheEntry (Pydantic v2): entry_id: str (uuid4), query_embedding: list[float],
  response_json: str, cached_at: datetime, hit_count: int=0.
SemanticCache class. Constructor: redis_client, embedder (OllamaEmbedder).
MAX_ENTRIES = 1000.
Key pattern: f"semantic:{entry_id}".
_cosine_similarity(a: list[float], b: list[float]) → float: numpy dot / (norm*norm).
get(query: str) → Optional[OrchestratorResult]:
  Embed query → query_embedding.
  keys = await redis_client.scan_keys("semantic:*").
  If no keys → return None.
  For each key: deserialise SemanticCacheEntry, compute cosine_similarity.
  best_sim = max similarities. If best_sim >= SEMANTIC_CACHE_THRESHOLD:
    Log: cache_type="semantic_hit", similarity_score=best_sim.
    Return deserialised OrchestratorResult from best matching entry.
  Log: cache_type="semantic_miss", cache_size=len(keys).
  Return None.
set(query: str, result: OrchestratorResult) → bool:
  keys = await redis_client.scan_keys("semantic:*").
  If len(keys) >= MAX_ENTRIES: delete oldest 50 keys (sort by cached_at, delete lowest).
  Embed query. Create SemanticCacheEntry. Store with TTL=RAG_CACHE_TTL.

## 13.4 cache/cache_manager.py
CacheStats (Pydantic v2): exact_hits: int=0, semantic_hits: int=0, misses: int=0.
  property hit_rate: float = (exact_hits+semantic_hits)/(exact_hits+semantic_hits+misses) if total>0 else 0.
CacheManager class. Constructor: exact_cache, semantic_cache.
  _stats: CacheStats (in-memory, resets on restart).
get(query: str) → Optional[OrchestratorResult]:
  result = await exact_cache.get(query). If result: _stats.exact_hits++. Return result.
  result = await semantic_cache.get(query). If result: _stats.semantic_hits++. Return result.
  _stats.misses++. Return None.
set(query: str, result: OrchestratorResult, cache_type: str="rag") → None:
  await asyncio.gather(exact_cache.set(query, result, cache_type), semantic_cache.set(query, result)).
cache_stats() → dict: return _stats.model_dump() with hit_rate.

## Validation: scripts/validate_phase13.py
- Exact same query: set then get → returns OrchestratorResult (not None).
- Exact hit is faster: benchmark 20 runs, assert median hit latency < median miss latency / 5.
- TTL test: set with short TTL (hack: manually set key with TTL=2), sleep 3s, get → None.
- Semantic hit: set "diabetes treatment options", get "treatment for diabetes" → assert hit (sim > 0.95).
- Semantic miss: set "diabetes", get "cancer treatment" → assert miss (sim < 0.95).
- Cache failure: mock redis_client.get to raise RedisError → assert get() returns None (no crash).
- hit_count increments: get same key 3 times, assert hit_count == 3 in stored value.
- cache_stats() returns dict with hit_rate field between 0 and 1.
- CacheManager.set stores in both exact and semantic caches.
