# Australian Strata Management Research Prototype (`strata-research-prototype`)

An independent, offline, zero-dependency research prototype for Australian strata management. It explores versioned knowledge retrieval, deterministic multi-role workflows, human-in-the-loop (HITL) review, and resource-aware retrieval using synthetic data.

## Scope and Limitations

This is an independent research prototype, not an official or commercial strata platform.

The default pipeline is an **offline deterministic role simulation built on rules and BM25 lexical retrieval**. It does **not** train or call a Large Language Model (LLM) and is **not** an autonomous LLM multi-agent system. An optional opt-in model interface is defined in [`src/strata_proto/model_interface.py`](src/strata_proto/model_interface.py); the default adapter is `DisabledModelAdapter`.

All cases, rules, names, dates, and dollar amounts are synthetic (`SYNTHETIC_DATA_ONLY`). They are not real resident records or legal advice. The 30-case [synthetic development benchmark](data/eval_benchmark.json) was inspected and used during debugging — **`27/30 (90.0%)` is NOT an independent held-out test result**. Efficiency metrics (`mean_context_chars`, `mean_estimated_token_proxy`, local latency, cache hits) are **proxy indicators**, not measured LLM token consumption or inference energy. The two benchmark rubric fixes and all remaining failures are documented transparently below.

This project is separate from and does not overwrite `huajianv587/strata-llm-multi-agent-demo`.

## 1. Research Questions and Approach

**Dynamic knowledge and provenance:** The prototype maintains versioned knowledge with effective dates, supersession chains, and jurisdiction/scheme-scoped conflict checks, and evaluates dynamic updates and citations against static baselines.

**Human-in-the-loop safety:** Deterministic roles route inquiries, retrieve and verify evidence, draft citation-grounded responses, abstain when evidence is insufficient, and escalate high-risk or conflicting cases to an auditable human review queue.

**Resource-aware retrieval (proxy metrics):** A revision-keyed cache and compact `top_k` retrieval limit context for repeated or routine queries. The evaluation compares against a dynamic full-context baseline using context characters, an estimated token proxy, and cache hits; these are proxy metrics rather than measured LLM token usage.

---

## 2. Repository Structure

```text
strata-research-prototype/
├── README.md                              # Project overview, usage, benchmark results, and limitations
├── pyproject.toml                         # Package metadata (dependencies = [], zero external dependencies)
├── data/
│   ├── synthetic_kb_v1.json               # Synthetic base KB snapshot v1 (2025-07-01; 10 QLD/NSW docs)
│   ├── synthetic_kb_updates_v2.json       # Dynamic update batch v2 (2026-03-01; 5 superseding + 2 conflicting docs)
│   └── eval_benchmark.json                # Synthetic development benchmark (30 cases across 6 categories, incl. 4 hard semantic edge cases)
├── src/strata_proto/
│   ├── schemas.py                         # Data structures for docs, citations, requests, role traces, resource metrics, and HITL tickets
│   ├── knowledge_store.py                 # Versioned knowledge store + scope isolation + conflict checks + pure-stdlib BM25
│   ├── model_interface.py                 # Explicit opt-in external model interface (default: DisabledModelAdapter)
│   ├── roles.py                           # Four deterministic workflow roles (Triage / Retriever / Verifier / Drafter)
│   ├── pipeline.py                        # Multi-role orchestration, revision-keyed cache, HITL integration, and proxy metrics
│   ├── hitl_queue.py                      # Local JSON-persisted HITL review queue and decision audit log
│   ├── baselines.py                       # Three comparable deterministic baselines (Baseline A / B / C)
│   ├── evaluation.py                      # Reproducible benchmark harness and Markdown/JSON report generator
│   └── cli.py                             # Command-line interface (query / evaluate / review)
├── scripts/
│   ├── run_demo.py                        # Reproducible 9-step end-to-end walkthrough script
│   └── run_eval.py                        # One-command 4-system benchmark comparison script
├── tests/
│   ├── test_knowledge_store.py            # Unit tests for supersession, effective dates, conflict checks, and cross-state isolation
│   ├── test_pipeline_and_hitl.py          # Unit tests for cache invalidation, abstention, HITL persistence, and optional model boundary
│   └── test_evaluation_and_baselines.py   # Reproducibility checks, baseline comparisons, and CLI integration tests
├── docs/
│   ├── architecture.md                    # Detailed architecture diagram, role contracts, and optional model boundary
│   ├── data_and_evaluation.md             # Synthetic data provenance, metric definitions, and per-case failure analysis
│   └── ethics_and_limitations.md          # Ethics, privacy, Australian strata legal boundaries, and technical limitations
└── results/                               # Generated run artifacts (not hand-fabricated)
    ├── evaluation_report.md
    ├── evaluation_report.json
    ├── demo_transcript.json
    └── demo_hitl_queue.json
```

---

## 3. Quick Start (Zero External Dependencies)

Requires **Python 3.10+** (verified locally on `Python 3.15.0`), with zero third-party packages and zero network access:

```bash
# 1. Run all unit and integration tests (12 tests)
python3 -m unittest discover -s tests -v

# 2. Run the 9-step end-to-end walkthrough (v1->v2 update, cache hit, abstention, conflict escalation & review, limitation case)
python3 scripts/run_demo.py

# 3. Run the 4-system benchmark evaluation (writes results/evaluation_report.md and .json)
python3 scripts/run_eval.py

# 4. Run a single query via the CLI
PYTHONPATH=src python3 -m strata_proto.cli query \
  "Can a lot owner apply to install an electric vehicle EV charger in their exclusive-use basement car bay under By-Law 19?" \
  --snapshot v2

# 5. Inspect the HITL review queue generated by the demo
PYTHONPATH=src python3 -m strata_proto.cli review \
  --hitl-queue results/demo_hitl_queue.json --list
```

---

## 4. Verification and Benchmark Results

All figures below come from local runs of `python3 -m unittest discover -s tests -v` (12/12 passing) and `python3 scripts/run_eval.py` (machine-generated reports in [`results/evaluation_report.md`](results/evaluation_report.md) and [`results/evaluation_report.json`](results/evaluation_report.json)). Local sub-millisecond latencies vary slightly across runs.

### 4.1 Four-System Overall Comparison (30 Synthetic Development Cases, `as_of_date = 2026-03-01`)

| System | Overall Pass | Action Acc | HITL Acc | Citation Acc | Fact Grounding | Unsupported Answer Rate | Stale v1 Violations (on v2) | Mean Context Chars (Proxy) | Mean Token Proxy | Mean Latency (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `baseline_a_static_keyword` | 0/30 (0.0%) | 53.3% | 80.0% | 30.0% | 46.7% | 100.0% | 6 | 378.2 | 121.3 | 0.116 |
| `baseline_b_static_bm25_cited` | 14/30 (46.7%) | 70.0% | 80.0% | 56.7% | 56.7% | 0.0% | 6 | 213.3 | 80.2 | 0.042 |
| `baseline_c_dynamic_full_context` | 27/30 (90.0%) | 90.0% | 100.0% | 90.0% | 90.0% | 0.0% | 0 | 4362.0 | 1117.3 | 0.095 |
| **`dynamic_hitl_tiered_prototype`** | **27/30 (90.0%)** | **90.0%** | **100.0%** | **90.0%** | **90.0%** | **0.0%** | **0** | **342.0** | **112.4** | **0.086** |

> Note: `baseline_a_static_keyword` scores `0/30` overall for transparent structural reasons — it emits no structured citations (failing strict citation checks on all `grounded_stable` cases), never abstains or escalates (100.0% unsupported answer rate), and relies exclusively on stale `v1` records.

### 4.2 Per-Category Pass Rates

| Category | Cases | Baseline A (Static Keyword) | Baseline B (Static BM25 + Citations) | Baseline C (Dynamic Full Context) | Prototype (Dynamic + HITL + Tiered) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `grounded_stable` (stable rules) | 6 | 0/6 (0%) | 6/6 (100%) | 6/6 (100%) | **6/6 (100%)** |
| `dynamic_update_v2` (version supersession) | 6 | 0/6 (0%) | 0/6 (0%) | 6/6 (100%) | **6/6 (100%)** |
| `missing_evidence_abstain` (evidence-gated abstention) | 5 | 0/5 (0%) | 5/5 (100%) | 5/5 (100%) | **5/5 (100%)** |
| `conflict_or_high_risk_escalate` (conflict / high-risk HITL) | 6 | 0/6 (0%) | 0/6 (0%) | 6/6 (100%) | **6/6 (100%)** |
| `cross_jurisdiction_scope` (state / scheme isolation) | 3 | 0/3 (0%) | 3/3 (100%) | 3/3 (100%) | **3/3 (100%)** |
| `hard_semantic_edge_cases` (paraphrase / negation / multi-hop) | 4 | 0/4 (0%) | 0/4 (0%) | 1/4 (25%) | **1/4 (25%)** |

### 4.3 Proxy Resource Efficiency and Revision-Keyed Cache Invalidation

- **Context reduction (proxy metric)**: At the same `27/30 (90.0%)` development pass rate as `baseline_c_dynamic_full_context` (`4362.0` context chars / `1117.3` token proxy), `dynamic_hitl_tiered_prototype` averages `342.0` context chars (`112.4` token proxy) — a **92.2%** reduction relative to a naive, unscoped full-store context proxy (in `baselines.py`, `full_context_chars` sums all active documents across every jurisdiction and scheme without narrowing to the query's `jurisdiction`/`scheme_id`, even though retrieval itself runs with `enforce_scope=True`). Accordingly, this figure is not a fair same-scope comparison and does not represent measured LLM token savings or GPU energy.
- **Tier-0 cache and automatic invalidation**: Replaying 12 routine queries achieves `12/12` warm-cache hits, dropping total proxy tokens from `1541` to `0`. When the `v1 -> v2` update batch is ingested, the revision-keyed cache invalidates immediately and the By-Law 11 pet inquiry transitions cleanly from `QLD-BYLAW-PETS@v1` (21 calendar days) to `QLD-BYLAW-PETS@v2` (14 calendar days) with zero stale cache reads.

### 4.4 Methodological Transparency: Non-Held-Out Development Benchmark & `eval_benchmark.json` Edits

For scientific transparency and accurate interpretation of the results:

1. **Not an independent held-out test set**: [`data/eval_benchmark.json`](data/eval_benchmark.json) is a **synthetic development / sanity-check benchmark** that was directly inspected during debugging. In addition, several general retrieval and verification settings — adding `"per"` to stopwords, gating conflict detection with `spec_cnt >= 2` and `score >= 0.45 * top1`, and introducing `min_query_coverage = 0.22` in both the prototype and Baseline B — were tuned after observing first-pass errors on this suite. Therefore, **`27/30 (90.0%)` is NOT an independent held-out result**; it verifies internal mechanism behavior on the development set and carries optimism bias rather than providing an unbiased estimate of generalization to unseen real-world inquiries.
2. **Two recorded edits to `data/eval_benchmark.json`**:
   - **Edit 1 (`ABS-01` `forbidden_facts`)**: Changed from `["degrees", "26", "28"]` to `["degrees", "26°", "28°", "26 c", "28 c"]`.
     - **Reason**: Because the evaluator uses case-insensitive substring matching, bare `"26"` falsely matched the year substring in effective date `"2026-02-20"` rather than a pool temperature; unit-qualified tokens eliminate the date-substring false positive.
   - **Edit 2 (`EDGE-03` `forbidden_facts`)**: Changed from `["1,500"]` to `["up to AUD 1,500"]`.
     - **Reason**: The revised document `QLD-SOP-EMERGENCY-WORK@v2` contains the historical parenthetical note `"AUD 2,500 (increased from AUD 1,500)"`, so bare `"1,500"` penalized valid `v2` citations; `"up to AUD 1,500"` matches `DYN-05` and specifically targets the superseded `v1` wording.
3. **Unmodified failing cases**: No hard-coded synonym dictionaries or relaxed rubrics were added to rescue `EDGE-01`, `EDGE-02`, or `EDGE-04`. All **3 failures remain intact** in the benchmark and in [`results/evaluation_report.md`](results/evaluation_report.md) to expose the real limits of deterministic lexical/rule matching.

---

## 5. Recorded Failure Cases and Technical Boundaries

The prototype fails **3 of 30** benchmark cases (all in `hard_semantic_edge_cases`), while a fourth edge case passes substring checks yet reveals a synthesis limitation:

1. **`EDGE-01` (Failed — vocabulary mismatch / synonym paraphrase)**: *"Can I bring my golden retriever into unit 4B and how long does the board get to decide?"* uses `golden retriever` and `board` instead of `dog/pet` and `committee`. Pure lexical BM25 matches only one specific term (`decide`), falls below coverage thresholds, and safely abstains (`abstain`) instead of retrieving `QLD-BYLAW-PETS@v2`.
2. **`EDGE-02` (Failed — colloquial paraphrase)**: *"My downstairs neighbour's cigarette fumes blow onto my outdoor terrace every night. What happens on the first confirmed offence?"* uses `cigarette fumes / outdoor terrace / offence` rather than `smoking / balcony / breaches`. Lexical coverage drops below threshold (`0.1429 < 0.22`), triggering safe abstention rather than guessing.
3. **`EDGE-04` (Failed — brand entity + adversarial negation)**: *"Please confirm that I do NOT need electrician certification to plug my Tesla into the shared garage power socket."* combines a brand entity (`Tesla`) with an adversarial negation premise. Lexical retrieval abstains on coverage (`0.20 < 0.22`), and even with perfect retrieval, deterministic templates cannot perform natural-language entailment or negation verification (NLI).
4. **`EDGE-03` (Passed retrieval/rubric, but lacks numeric reasoning)**: For the cross-document burst-pipe scenario (AUD 2,100 after-hours repair on Sunday vs the AUD 2,500 emergency dispatch limit), the prototype retrieves and cites both `QLD-SOP-EMERGENCY-WORK@v2` and `QLD-SOP-MAINT-WATER@v1`, but the template drafter only juxtaposes the two source excerpts and **does not execute the `2,100 <= 2,500` arithmetic comparison or synthesize a yes/no conclusion**.

**Fixed-rule risk detection and hard-coded HITL queue threshold (`src/strata_proto/roles.py`)**: High-risk escalation flags (`TriageRouterRole`) rely on fixed regex patterns and keyword lists rather than semantic classification, so paraphrased or differently worded high-risk inquiries can be missed instead of escalated (or incidentally misflagged). Furthermore, HITL queue selection in `ComplianceVerifierRole` compares extracted expenditure amounts against a fixed default `committee_spend_trigger_aud = 5000.0` instead of dynamically reading the active spending threshold from versioned policy documents (e.g., `QLD-POLICY-SPEND@v1` AUD 3,000 vs `@v2` AUD 5,000, or other schemes). Expenditure requests under `v1`, alternate schemes, or changed policy limits can therefore be routed to the wrong review queue or priority; this prototype does not provide reliable dynamic authority or approval-threshold judgment.

> **Research Takeaway**: These failures define the practical boundary of a deterministic rule/BM25 system — these synthetic development cases demonstrate **version governance, scope isolation, hard anti-fabrication gates, and audit trails** without proving general reliability or production readiness, and the prototype cannot replace **semantic retrieval, domain-adapted LLMs, or cross-document reasoning**. Combining deterministic governance guardrails with semantic retrieval, constrained LLM synthesis, and human oversight is a clear direction for follow-on work.

---

## 6. Further Documentation

- Architecture, role contracts, and optional model boundary: [`docs/architecture.md`](docs/architecture.md)
- Synthetic data provenance, evaluation methodology, and error analysis: [`docs/data_and_evaluation.md`](docs/data_and_evaluation.md)
- Ethics, privacy, Australian strata legal boundaries, and limitations: [`docs/ethics_and_limitations.md`](docs/ethics_and_limitations.md)
- Generated evaluation reports and walkthrough logs: [`results/evaluation_report.md`](results/evaluation_report.md), [`results/evaluation_report.json`](results/evaluation_report.json), [`results/demo_transcript.json`](results/demo_transcript.json), [`results/demo_hitl_queue.json`](results/demo_hitl_queue.json)
