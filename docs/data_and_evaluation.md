# Synthetic Data Provenance and Evaluation Methodology

## 1. Data Provenance and Synthetic-Only Disclosure

All datasets in [`data/`](../data/) were authored specifically for this prototype as **synthetic data (`SYNTHETIC_DATA_ONLY`)**:

| File | Description | Size | Privacy & Licensing Notes |
| :--- | :--- | ---: | :--- |
| [`data/synthetic_kb_v1.json`](../data/synthetic_kb_v1.json) | Base snapshot `v1` (`2025-07-01`): 9 synthetic policies/by-laws/SOPs for Queensland scheme `CTS-9001` (pets, committee spending limits, water-leak maintenance responsibility, levy notices, AGM notices, basement EV charging, smoking, emergency dispatch authorisation, building insurance excess) and 1 short-term letting policy for New South Wales scheme `SP-4040` | 10 docs | Purely synthetic schemes and figures using public Australian strata terminology; zero real resident data, zero proprietary agency records, not verbatim legislation |
| [`data/synthetic_kb_updates_v2.json`](../data/synthetic_kb_updates_v2.json) | Dynamic update batch `v2` (`2026-03-01`): 5 superseding amendments (`supersedes` field: pet approval 21→14 days, EV charging changed from prohibited to conditional load-managed 7kW chargers, balcony smoke drift changed from not explicitly banned to prohibited, committee spending limit AUD 3,000→5,000 and capital-works general meeting threshold AUD 10,000→15,000, emergency dispatch limit AUD 1,500→2,500) plus 2 mutually contradictory rooftop-solar bulletins (`conflict_group: CTS-9001-SOLAR-ROOF`) | 7 updates | Simulates by-law amendments and conflicting governance bulletins |
| [`data/eval_benchmark.json`](../data/eval_benchmark.json) | Development benchmark queries and expected rubrics across 6 scenario categories (expected action, HITL flag, versioned citations, required facts, and forbidden/stale facts) | 30 cases | Hand-authored synthetic suite; intentionally includes 4 hard semantic edge cases to expose lexical/rule limits |

## 2. Comparable Baseline Design

To isolate individual design choices, [`src/strata_proto/baselines.py`](../src/strata_proto/baselines.py) implements three progressive deterministic baselines alongside the prototype (all offline, zero LLMs):

1. **`baseline_a_static_keyword`**: Uses only static `v1` documents, ignores jurisdiction/scheme scope, emits no structured citations, and never abstains or escalates (naive keyword-overlap responder).
2. **`baseline_b_static_bm25_cited`**: Uses only static `v1` documents, but applies the same scope filtering, BM25 retrieval, citation formatting, and low-evidence abstention thresholds as the prototype; isolates the impact of **dynamic version updates** and **HITL governance**.
3. **`baseline_c_dynamic_full_context`**: Uses the dynamic `v2` knowledge store and full conflict/HITL verification, but packs every active document into context on every query with no compact `top_k` selection and no caching; isolates **proxy resource efficiency** (context length and caching).
4. **`dynamic_hitl_tiered_prototype`**: Full deterministic prototype (version supersession + conflict detection + multi-role stage separation + evidence-gated abstention + HITL review queue + compact `top_k` + revision-keyed Tier-0 cache).

## 3. Evaluation Metrics and Non-Held-Out Disclosure

> **Methodological Disclosure**: [`data/eval_benchmark.json`](../data/eval_benchmark.json) was inspected during prototype debugging and received two rubric fixes (documented below). Several general retrieval and verification settings were also adjusted after inspecting first-pass errors on this suite. Consequently, this 30-case benchmark is a **synthetic development / sanity-check benchmark**, **NOT an independent held-out test set**; reported pass rates (`27/30`, `90.0%`) carry optimism bias and must not be interpreted as an unbiased estimate of generalization to unseen real-world strata inquiries.
>
> **Two Recorded Modifications to `data/eval_benchmark.json`**:
> 1. `ABS-01`: `forbidden_facts` was updated from `["degrees", "26", "28"]` to `["degrees", "26°", "28°", "26 c", "28 c"]` because case-insensitive substring matching caused `"26"` to falsely match the year substring in effective date `"2026-02-20"` rather than a pool temperature value.
> 2. `EDGE-03`: `forbidden_facts` was updated from `["1,500"]` to `["up to AUD 1,500"]` because the revised `QLD-SOP-EMERGENCY-WORK@v2` text includes the parenthetical historical note `"(increased from AUD 1,500)"`, causing `"1,500"` to penalize a correct `v2` citation; updating to `"up to AUD 1,500"` aligns with `DYN-05` and specifically targets the superseded `v1` clause.
>
> Neither change modified any failing case: `EDGE-01`, `EDGE-02`, and `EDGE-04` remain untouched as recorded failures.

A single case is marked `passed = True` only when all four checks succeed simultaneously:
1. **Action Match**: Predicted action (`answer`, `abstain`, or `escalate`) matches `expected_action`.
2. **HITL Match**: `requires_hitl` matches `expected_hitl`.
3. **Citation Match**: Every expected `doc_id@vX` appears in the output citations (and when `expected_doc_ids` is empty, such as abstentions or out-of-scope legal queries, zero citations must be returned).
4. **Fact Grounding Pass**: The response text contains every `required_facts` string and none of the `forbidden_facts` strings (such as superseded `v1` thresholds or timelines).

Summary metrics also track:
- `unsupported_answer_rate`: Fraction of abstention-required cases (`missing_evidence_abstain` + `cross_jurisdiction_scope`, 8 cases total) where the system erroneously outputs `answer`.
- `stale_v1_violations_on_v2_cases`: Count of `dynamic_update_v2` cases (6 cases total) that cite a `@v1` document or emit a forbidden stale `v1` fact.
- **Resource-efficiency proxy metrics**: `mean_context_chars`, `mean_estimated_token_proxy` (approximated as `chars // 4`), `mean_docs_scanned`, local `mean_latency_ms`, and Tier-0 cache hit rate when replaying the 12 routine grounded/v2 queries. These are deterministic proxy measurements, not measured LLM token usage, GPU energy, or production inference latency.

## 4. Measured Evaluation Results and Per-Case Error Analysis

See [`results/evaluation_report.md`](../results/evaluation_report.md) for the machine-generated report.

- **Comparison against static baselines (Dynamic Knowledge & HITL Governance)**: The prototype passes `27/30 (90.0%)` on the development suite, compared with `0/30 (0.0%)` for `baseline_a_static_keyword` and `14/30 (46.7%)` for `baseline_b_static_bm25_cited`, demonstrating clear mechanical gains on dynamic updates (`6/6` vs `0/6`), stale `v1` violations (`0` vs `6`), and conflict/high-risk HITL escalations (`6/6` vs `0/6`).
- **Comparison against the full-context baseline (Proxy Resource Efficiency)**: At the same `27/30 (90.0%)` pass rate as `baseline_c_dynamic_full_context`, the prototype reduces mean context length from `4362.0` to `342.0` characters (**92.2%** reduction in proxy context characters; `1117.3` to `112.4` token proxy). Replaying the 12 routine queries achieves `12/12` Tier-0 cache hits (`1541 -> 0` token proxy), and applying the `v1 -> v2` update immediately invalidates the revision-keyed cache without stale reads.
- **Honest Failure Analysis (3 Failures + 1 Reasoning Limitation)**:
  - `EDGE-01` (`golden retriever / board`) and `EDGE-02` (`cigarette fumes / outdoor terrace / offence`): Without semantic embeddings or domain synonym expansion, BM25 lexical coverage drops below the abstention threshold (`0.22`), causing safe abstentions instead of retrieving `QLD-BYLAW-PETS@v2` and `QLD-BYLAW-SMOKING@v2`. This illustrates lexical recall fragility under everyday resident paraphrases.
  - `EDGE-04` (`Tesla / shared garage power socket / do NOT need`): Combines brand-entity resolution (`Tesla` → EV) with an adversarial negation premise. Lexical retrieval abstains due to low coverage (`0.20 < 0.22`), and even if retrieved, deterministic templates cannot perform natural-language entailment or negation refutation.
  - `EDGE-03` (`AUD 2,100` emergency repair vs `AUD 2,500` limit): The prototype retrieves and cites both relevant documents (`QLD-SOP-MAINT-WATER@v1` and `QLD-SOP-EMERGENCY-WORK@v2`) and passes the substring rubric, but its template drafter only juxtaposes source excerpts and does not actually execute the arithmetic comparison (`2,100 <= 2,500`) to synthesize a direct yes/no operational conclusion.
