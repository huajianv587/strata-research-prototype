# System Architecture and Module Design

> **Implementation Disclosure**: By default, this prototype runs strictly on **deterministic rules and pure-stdlib BM25 lexical retrieval**. It does not include or invoke a Large Language Model (LLM) and does not claim to implement autonomous LLM multi-agent collaboration. In this repository, "multi-role" refers to **decoupled deterministic processing stages and a human-in-the-loop (HITL) review workflow**.

## 1. End-to-End Data Flow

```mermaid
flowchart TD
    U["User / Lot Owner / Strata Manager Request (QueryRequest)"] --> C{"Tier-0 Revision-Keyed Cache<br/>(kb_revision + scope + query)"}
    C -- "Hit (non-HITL routine results only)" --> OUT["WorkflowResult (TIER_0_CACHE, 0 retrieval overhead)"]
    C -- "Miss" --> R1["Stage 1: TriageRouterRole<br/>(rule-based intent classification / risk flags / amount extraction / top_k budget)"]
    R1 --> R2["Stage 2: EvidenceRetrieverRole<br/>(DynamicKnowledgeStore: supersession + effective date + state/scheme isolation + conflict detection)"]
    R2 --> R3["Stage 3: ComplianceVerifierRole<br/>(evidence coverage thresholds / conflict blocking / legal & high-risk HITL gates)"]
    R3 --> D{"Decision Branch"}
    D -- "abstain (insufficient evidence or scope mismatch)" --> R4A["Stage 4: ActionDrafterRole<br/>Draft structured abstention and referral guidance"]
    D -- "escalate (legal advice / conflicting clauses / high-risk approval)" --> R4E["Stage 4: ActionDrafterRole<br/>Draft escalation brief + citation list"] --> R5["Stage 5: HumanReviewGateRole<br/>Enqueue HITLReviewQueue ticket (pending_review)"]
    D -- "answer (evidence passed verification)" --> M{"Optional Model Interface<br/>OptionalModelAdapter"}
    M -- "Disabled by default (DisabledModelAdapter)" --> R4D["Stage 4: Deterministic citation-grounded template drafting"]
    M -- "Explicitly connected by user" --> R4M["Constrained synthesis over verified citations only"]
    R4A --> OUT2["WorkflowResult + RoleTrace + ResourceMetrics"]
    R5 --> OUT2
    R4D --> OUT2
    R4M --> OUT2
```

## 2. Core Module Responsibilities

1. **Dynamic Versioned Knowledge Store ([`src/strata_proto/knowledge_store.py`](../src/strata_proto/knowledge_store.py))**
   - Each document carries a globally unique versioned identifier `doc_id@vX`, `jurisdiction` (e.g., `QLD`/`NSW`), `scheme_id` (e.g., `CTS-9001`/`SP-4040`), `effective_date`, `supersedes`, and an optional `conflict_group`.
   - `apply_update_file()` ingests incremental update batches at runtime (e.g., `v1 -> v2`), maintains supersession links, and increments `store.revision`, automatically invalidating stale cached results.
   - Conflict detection applies a topical relevance gate (requiring a matched document to have `specific_overlap >= 2` and a score at least 45% of the top-1 score) so that single incidental high-frequency words do not falsely trigger conflict escalations.

2. **Deterministic Multi-Role Workflow ([`src/strata_proto/roles.py`](../src/strata_proto/roles.py) & [`src/strata_proto/pipeline.py`](../src/strata_proto/pipeline.py))**
   - `TriageRouterRole` (`deterministic_rule_classifier`): Uses regular expressions and domain keyword lists to classify intent (maintenance, by-law, finance, governance, insurance, or legal dispute), detect risk signals (litigation/QCAT tribunal, formal contravention notices, hardship waivers, expenditure approval actions, insurance excess disputes), extract AUD amounts, and set the retrieval budget (`top_k=2` for routine queries, `top_k=3` for complex or flagged requests).
   - `EvidenceRetrieverRole` (`deterministic_bm25_lexical_retrieval`): Executes pure-stdlib BM25 retrieval strictly within the `(jurisdiction, scheme_id, as_of_date)` scope, returning structured `Citation` objects and supersession notes.
   - `ComplianceVerifierRole` (`deterministic_policy_gate`): Applies five ordered safety gates:
     1. Legal advice or tribunal dispute requests are escalated immediately (`LEGAL_ADVICE_OUT_OF_SCOPE`);
     2. Requests targeting a jurisdiction/scheme with zero active documents abstain immediately (`JURISDICTION_OR_SCHEME_OUT_OF_SCOPE`);
     3. Active conflicting document groups force human escalation (`CONFLICTING_ACTIVE_EVIDENCE`);
     4. High-risk operational actions are routed to the human review queue (`HITL_REQUIRED_*`);
     5. Evidence sufficiency thresholds (`top_score >= 2.0`, `top_specific_overlap >= 2`, `top_query_coverage >= 0.22`) gate automatic answers; queries below threshold abstain (`INSUFFICIENT_GROUNDED_EVIDENCE`).
   - `ActionDrafterRole` (`deterministic_template_drafter`): Produces structured answers with inline `[doc_id@vX]` citations and source references, abstention explanations, or HITL escalation briefs.
   - `HumanReviewGateRole` (`deterministic_hitl_gate`) + [`HITLReviewQueue`](../src/strata_proto/hitl_queue.py): Persists review tickets (`pending_review`) to local JSON and records auditable human decisions (`approved`, `rejected`, or `escalated_external`) with reviewer identity, timestamp, and notes.

3. **Optional External Model Adapter Boundary ([`src/strata_proto/model_interface.py`](../src/strata_proto/model_interface.py))**
   - Defines the abstract base class `OptionalModelAdapter`, whose input is restricted to a `ModelSynthesisRequest(query, jurisdiction, scheme_id, citations, max_output_tokens)` containing only citations already approved by `ComplianceVerifierRole`.
   - The default `DisabledModelAdapter` performs zero external calls and zero network I/O; unit tests use an in-memory test double (`MockOptionalModelAdapter`) to verify the contract (including confirming that `abstain` and `escalate` branches never invoke the adapter).
   - Future studies connecting a local inference backend (e.g., Ollama / vLLM) or an external API can subclass `OptionalModelAdapter` and pass it explicitly via `StrataMultiRolePipeline(store, model_adapter=...)` without modifying upstream governance or auditing logic.
