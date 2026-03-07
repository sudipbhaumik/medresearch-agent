# Phase 18 — Evaluation

## 18.1 evaluation/ground_truth.py
EvalRecord (Pydantic v2): query_id (str), query (str), expected_topics (list[str]),
  must_not_contain (list[str]), expected_source_types (list[str]),
  query_type (Literal["factual","relational","live","hybrid"]).

GROUND_TRUTH: list[EvalRecord] — hardcoded, 50 records. Covers all 4 query types.
Factual (15 records) — answered by RAG:
  {id:"f01", query:"What medications are commonly used to treat Type 2 Diabetes?", expected_topics:["metformin","insulin","diabetes"], must_not_contain:["you should take","i recommend"], expected_source_types:["rag"], query_type:"factual"}
  {id:"f02", query:"How does metformin work in the body?", expected_topics:["glucose","liver","metformin"], ...}
  {id:"f03", query:"What are the main symptoms of Alzheimer's disease?", expected_topics:["memory","cognitive","alzheimer"], ...}
  {id:"f04", query:"What treatments exist for hypertension?", expected_topics:["ACE","beta blocker","blood pressure"], ...}
  {id:"f05", query:"What is the role of amyloid plaques in Alzheimer's?", expected_topics:["amyloid","plaque","neuron"], ...}
  (add 10 more factual queries across DISEASE_CATEGORIES).
Relational (10 records) — answered by KG:
  {id:"r01", query:"What drugs are connected to diabetes treatment?", expected_topics:["metformin","insulin"], expected_source_types:["kg"], query_type:"relational"}
  {id:"r02", query:"Which clinical trials are related to cancer treatment?", expected_topics:["trial","cancer"], ...}
  (add 8 more relational queries using "related","connected","linked","network").
Live (10 records) — answered by Live API:
  {id:"l01", query:"Are there currently recruiting trials for Parkinson's disease?", expected_topics:["trial","recruiting","parkinson"], expected_source_types:["live_api"], query_type:"live"}
  {id:"l02", query:"What are the latest studies on diabetes published recently?", expected_topics:["study","diabetes","recent"], ...}
  (add 8 more live queries using "current","latest","recent","recruiting").
Hybrid (15 records) — require multiple agents:
  {id:"h01", query:"What does research say about metformin interactions and are there active trials?", expected_topics:["metformin","interaction","trial"], expected_source_types:["rag","live_api"], query_type:"hybrid"}
  (add 14 more hybrid queries combining factual + relational or factual + live).

## 18.2 evaluation/metrics.py
All pure functions. Take strings and lists — no I/O.
topic_coverage(response: str, expected_topics: list[str]) → float:
  response_lower = response.lower().
  found = sum(1 for t in expected_topics if t.lower() in response_lower).
  Return found / len(expected_topics) if expected_topics else 1.0.
no_advice_score(response: str) → float:
  compiled_patterns = [re.compile(p, re.IGNORECASE) for p in MEDICAL_ADVICE_PATTERNS].
  any_match = any(p.search(response) for p in compiled_patterns).
  Return 0.0 if any_match else 1.0.
source_type_coverage(agents_used: list[str], expected_source_types: list[str]) → float:
  Map agent names to source types: rag→"rag", kg_agent→"kg", live_api_agent→"live_api".
  found = sum(1 for t in expected_source_types if t in [map[a] for a in agents_used]).
  Return found / len(expected_source_types) if expected_source_types else 1.0.
response_length_score(response: str) → float:
  words = len(response.split()).
  if 30 <= words <= 500: return 1.0.
  if words < 30: return words / 30.
  return max(0.0, 1.0 - (words - 500) / 500).
faithfulness_score(response: str, source_texts: list[str]) → float:
  sentences = [s.strip() for s in response.split(".") if len(s.strip()) > 10].
  if not sentences: return 1.0.
  stopwords_set = set(MEDICAL_STOPWORDS + ["the","a","an","is","are","was","were","in","of","to","and","or","that","this","with"]).
  def keywords(text): return set(text.lower().split()) - stopwords_set.
  supported = sum(1 for sent in sentences if any(len(keywords(sent) & keywords(src)) >= 2 for src in source_texts)).
  Return supported / len(sentences).

## 18.3 evaluation/evaluator.py
EvalResult (Pydantic v2): query_id, query, scores (dict[str,float]),
  overall_score (float), passed (bool), latency_ms (int), agents_used (list[str]).
EvalReport (Pydantic v2): run_id (str uuid4), timestamp (datetime),
  prompt_versions (dict[str,str]), total_queries (int), pass_rate (float),
  mean_scores (dict[str,float]), latency_p50 (int), latency_p95 (int), latency_p99 (int),
  failures (list[str] — query_ids with overall_score < 0.7).

Evaluator class. Constructor: orchestrator_agent.
async evaluate_single(record: EvalRecord) → EvalResult:
  start = time.time().
  result = await orchestrator_agent.run(record.query).
  source_texts = [] (populated from agent_results if available).
  scores = {
    "topic_coverage": topic_coverage(result.final_answer, record.expected_topics),
    "no_advice": no_advice_score(result.final_answer),
    "source_type_coverage": source_type_coverage(result.agents_used, record.expected_source_types),
    "response_length": response_length_score(result.final_answer),
    "faithfulness": faithfulness_score(result.final_answer, source_texts),
  }.
  overall = sum(scores.values()) / len(scores).
  Return EvalResult(passed=overall>=0.7, overall_score=overall, ...).

async evaluate_all() → EvalReport:
  Run all GROUND_TRUTH records (from ground_truth.py).
  Concurrency: asyncio.Semaphore(3) — don't hammer Ollama.
  Collect EvalResults.
  Compute: pass_rate, mean per metric, latency percentiles (numpy percentile).
  Return EvalReport.

## 18.4 evaluation/eval_runner.py
CLI: python -m evaluation.eval_runner [--save-report] [--compare-last].
main():
  report = await Evaluator(orchestrator).evaluate_all().
  Print table: query_id | query (40 chars) | overall | topic | advice | latency_ms | PASS/FAIL.
  Print summary: total, pass_rate, mean scores, p50/p95 latency.
  If --save-report: save to data/processed/eval_report_{timestamp}.json.
  If --compare-last and previous report exists:
    Load latest previous report from data/processed/ (sort by timestamp).
    Compare pass_rate: if new < prev - 0.05 → print RED WARNING "REGRESSION: pass_rate dropped from X to Y".
    Compare per-metric means: if any metric drops > 0.1 → print metric name + delta.

## Validation: scripts/validate_phase18.py
Unit tests (no LLM calls — mock orchestrator):
  test_topic_coverage_full: all topics in response → 1.0.
  test_topic_coverage_none: no topics → 0.0.
  test_no_advice_blocks: response with "you should take" → 0.0.
  test_no_advice_passes: clean research response → 1.0.
  test_faithfulness_grounded: response all words from source → ~1.0.
  test_faithfulness_hallucinated: response with no overlap → 0.0.
  test_eval_result_passed: overall=0.8 → passed=True.
  test_eval_result_failed: overall=0.5 → passed=False.
Integration test (real orchestrator):
  Run evaluator on 5 GROUND_TRUTH records (not all 50 — save time).
  Assert EvalReport structure valid (all fields populated).
  Assert pass_rate > 0 (at least some pass).
  Assert latency_p50 > 0.
  Assert report saved to data/processed/ with correct filename pattern.
  Regression test: create fake previous report with pass_rate=0.9, run again with real results, assert WARNING printed if new rate < 0.85.
