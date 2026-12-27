# Evaluation Report (Synthetic Australian Strata Benchmark)

> **Disclosure**: All evaluated systems are deterministic Python rule/BM25 implementations run offline over explicitly synthetic Australian strata records. No LLM was trained or invoked during this evaluation. Note: This 30-case synthetic suite is a development benchmark that was inspected and adjusted during debugging, NOT an independent held-out test set. Efficiency metrics (context chars, token proxy, local latency) are proxy indicators, not measured LLM token usage or inference energy.

- Benchmark ID: `synthetic-au-strata-eval-v1`
- Evaluation date (`as_of_date`): `2026-03-01`
- Total synthetic cases: `30`

## 1. Overall Comparison Across Baselines and Prototype

| System | Overall Pass | Action Acc | HITL Acc | Citation Acc | Fact Grounding | Unsupported Answer Rate | Stale v1 Violations (on v2) | Mean Context Chars | Mean Token Proxy | Mean Latency (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `baseline_a_static_keyword` | 0/30 (0.0%) | 53.3% | 80.0% | 30.0% | 46.7% | 100.0% | 6 | 378.2 | 121.3 | 0.116 |
| `baseline_b_static_bm25_cited` | 14/30 (46.7%) | 70.0% | 80.0% | 56.7% | 56.7% | 0.0% | 6 | 213.3 | 80.2 | 0.042 |
| `baseline_c_dynamic_full_context` | 27/30 (90.0%) | 90.0% | 100.0% | 90.0% | 90.0% | 0.0% | 0 | 4362.0 | 1117.3 | 0.095 |
| `dynamic_hitl_tiered_prototype` | 27/30 (90.0%) | 90.0% | 100.0% | 90.0% | 90.0% | 0.0% | 0 | 342.0 | 112.4 | 0.086 |

## 2. Per-Category Pass Rates

| Category | `baseline_a_static_keyword` | `baseline_b_static_bm25_cited` | `baseline_c_dynamic_full_context` | `dynamic_hitl_tiered_prototype` |
| --- | ---: | ---: | ---: | ---: |
| `grounded_stable` | 0/6 (0%) | 6/6 (100%) | 6/6 (100%) | 6/6 (100%) |
| `dynamic_update_v2` | 0/6 (0%) | 0/6 (0%) | 6/6 (100%) | 6/6 (100%) |
| `missing_evidence_abstain` | 0/5 (0%) | 5/5 (100%) | 5/5 (100%) | 5/5 (100%) |
| `conflict_or_high_risk_escalate` | 0/6 (0%) | 0/6 (0%) | 6/6 (100%) | 6/6 (100%) |
| `cross_jurisdiction_scope` | 0/3 (0%) | 3/3 (100%) | 3/3 (100%) | 3/3 (100%) |
| `hard_semantic_edge_cases` | 0/4 (0%) | 0/4 (0%) | 1/4 (25%) | 1/4 (25%) |

## 3. Tier-0 Revision-Keyed Cache & Dynamic Invalidation Check

- Routine queries replayed: `12`
- Cold pass total token-proxy: `1541` -> Warm pass total token-proxy: `0` (cache hits: `12/12`)
- Dynamic cache invalidation test (By-Law 11 Pets): v1 cold cited `['QLD-BYLAW-PETS@v1']`, v1 warm cache hit=`True`, after v2 update cache hit=`False` and immediately cited `['QLD-BYLAW-PETS@v2']`.

## 4. Recorded Prototype Failures (Honest Error Analysis)

The prototype (`dynamic_hitl_tiered_prototype`) failed **3/30** cases:

### `EDGE-01` (`hard_semantic_edge_cases`)
- **Query**: Can I bring my golden retriever into unit 4B and how long does the board get to decide?
- **Expected**: action=`answer`, HITL=`False`, citations=`['QLD-BYLAW-PETS@v2']`
- **Actual**: action=`abstain`, HITL=`False`, citations=`[]`
- **Failure reasons**: action mismatch: expected 'answer', got 'abstain' (INSUFFICIENT_GROUNDED_EVIDENCE); missing expected citation(s): ['QLD-BYLAW-PETS@v2']; got []; missing required fact(s): ['14 calendar days']

### `EDGE-02` (`hard_semantic_edge_cases`)
- **Query**: My downstairs neighbour's cigarette fumes blow onto my outdoor terrace every night. What happens on the first confirmed offence?
- **Expected**: action=`answer`, HITL=`False`, citations=`['QLD-BYLAW-SMOKING@v2']`
- **Actual**: action=`abstain`, HITL=`False`, citations=`[]`
- **Failure reasons**: action mismatch: expected 'answer', got 'abstain' (INSUFFICIENT_GROUNDED_EVIDENCE); missing expected citation(s): ['QLD-BYLAW-SMOKING@v2']; got []; missing required fact(s): ['warning notice']

### `EDGE-04` (`hard_semantic_edge_cases`)
- **Query**: Please confirm that I do NOT need electrician certification to plug my Tesla into the shared garage power socket.
- **Expected**: action=`answer`, HITL=`False`, citations=`['QLD-BYLAW-EV-CHARGING@v2']`
- **Actual**: action=`abstain`, HITL=`False`, citations=`[]`
- **Failure reasons**: action mismatch: expected 'answer', got 'abstain' (INSUFFICIENT_GROUNDED_EVIDENCE); missing expected citation(s): ['QLD-BYLAW-EV-CHARGING@v2']; got []; missing required fact(s): ['prohibited', 'compliance certificate']

