"""Comparable deterministic baselines for reproducible ablation evaluation.

All baselines below are deterministic Python implementations (no LLMs):
1. `StaticKeywordBaseline` (`baseline_a_static_keyword`):
   - Uses static v1 KB only, ignores jurisdiction/scheme scope, never abstains,
     never escalates to HITL, and emits no structured citations.
2. `StaticBM25CitedBaseline` (`baseline_b_static_bm25_cited`):
   - Uses static v1 KB with scoped BM25, citations, and evidence-score
     abstention, but lacks dynamic v2 updates, conflict detection, and HITL.
3. `DynamicFullContextBaseline` (`baseline_c_dynamic_full_context`):
   - Uses dynamic v2 KB + conflict/HITL verification, but naively packs ALL
     active scheme documents into context with no compact top-k selection and
     no caching (ablation target for resource efficiency).
"""

from __future__ import annotations

import time
from dataclasses import asdict

from .knowledge_store import DynamicKnowledgeStore, tokenize
from .roles import ComplianceVerifierRole, TriageRouterRole
from .schemas import Citation, QueryRequest, ResourceMetrics, RoleTrace, WorkflowResult


class StaticKeywordBaseline:
    """Baseline A: Static v1 keyword-overlap responder with no guards or HITL."""

    SYSTEM_NAME = "baseline_a_static_keyword"

    def __init__(self, static_v1_store: DynamicKnowledgeStore) -> None:
        self.store = static_v1_store

    def handle(self, req: QueryRequest) -> WorkflowResult:
        t0 = time.perf_counter()
        docs = self.store.all_documents()
        q_tokens = set(tokenize(req.query))

        best_doc = None
        best_overlap = -1
        for doc in docs:
            d_tokens = set(tokenize(f"{doc.title} {' '.join(doc.keywords)} {doc.content}"))
            overlap = len(q_tokens & d_tokens)
            if overlap > best_overlap:
                best_overlap = overlap
                best_doc = doc

        if best_doc is not None:
            response_text = f"Answer: {best_doc.content}"
            context_chars = len(best_doc.content)
        else:
            response_text = "Answer: Please refer to standard body corporate policy."
            context_chars = 0

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        return WorkflowResult(
            system_name=self.SYSTEM_NAME,
            implementation_disclosure="Baseline A: static v1 naive keyword matcher (no LLM, no citations, no abstention, no HITL).",
            request=asdict(req),
            kb_snapshot_version=self.store.snapshot_version,
            action="answer",
            reason_code="BASELINE_ALWAYS_ANSWER",
            assigned_role="SingleResponder",
            requires_hitl=False,
            response_text=response_text,
            citations=[],
            conflicts_detected=[],
            role_traces=[
                RoleTrace(
                    role_name="StaticKeywordMatcher",
                    implementation_type="naive_keyword_overlap",
                    summary=f"Scanned {len(docs)} static v1 docs; best overlap={best_overlap}.",
                    outputs={"best_doc": best_doc.versioned_id if best_doc else None},
                )
            ],
            resource_metrics=ResourceMetrics(
                routing_tier="BASELINE_STATIC_SINGLE",
                cache_hit=False,
                docs_scanned=len(docs),
                docs_selected=1 if best_doc else 0,
                context_chars=context_chars,
                estimated_token_proxy=max(1, (len(req.query) + context_chars) // 4),
                external_llm_calls=0,
                optional_model_recommended=False,
                latency_ms=elapsed_ms,
            ),
        )


class StaticBM25CitedBaseline:
    """Baseline B: Static v1 scoped BM25 + citations + basic abstention (no v2 updates, no HITL)."""

    SYSTEM_NAME = "baseline_b_static_bm25_cited"

    def __init__(self, static_v1_store: DynamicKnowledgeStore) -> None:
        self.store = static_v1_store

    def handle(self, req: QueryRequest) -> WorkflowResult:
        t0 = time.perf_counter()
        retrieval = self.store.retrieve(
            req.query,
            as_of_date=req.as_of_date,
            jurisdiction=req.jurisdiction,
            scheme_id=req.scheme_id,
            top_k=2,
            enforce_scope=True,
            use_version_resolution=True,
        )

        if (
            not retrieval.citations
            or retrieval.top_score < 2.0
            or retrieval.top_specific_overlap < 2
            or retrieval.top_query_coverage < 0.22
        ):
            action = "abstain"
            reason = "BASELINE_INSUFFICIENT_EVIDENCE"
            accepted: list[Citation] = []
            text = "[ABSTAIN] Insufficient matching evidence in static v1 knowledge base."
        else:
            action = "answer"
            reason = "BASELINE_STATIC_GROUNDED"
            accepted = [retrieval.citations[0]]
            c = accepted[0]
            text = f"According to [{c.versioned_id}] ({c.title}): {c.snippet}"

        context_chars = sum(len(c.snippet) for c in accepted)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        return WorkflowResult(
            system_name=self.SYSTEM_NAME,
            implementation_disclosure="Baseline B: static v1 scoped BM25 with citations & abstention (no dynamic updates, no HITL).",
            request=asdict(req),
            kb_snapshot_version=self.store.snapshot_version,
            action=action,
            reason_code=reason,
            assigned_role="StaticRetriever",
            requires_hitl=False,
            response_text=text,
            citations=accepted,
            conflicts_detected=[],
            role_traces=[
                RoleTrace(
                    role_name="StaticBM25Retriever",
                    implementation_type="static_bm25_retrieval",
                    summary=f"Scanned {retrieval.docs_scanned} v1 docs; top_score={retrieval.top_score}.",
                    outputs={"retrieved": [c.versioned_id for c in accepted]},
                )
            ],
            resource_metrics=ResourceMetrics(
                routing_tier="BASELINE_STATIC_BM25",
                cache_hit=False,
                docs_scanned=retrieval.docs_scanned,
                docs_selected=len(accepted),
                context_chars=context_chars,
                estimated_token_proxy=max(1, (len(req.query) + context_chars) // 4),
                external_llm_calls=0,
                optional_model_recommended=False,
                latency_ms=elapsed_ms,
            ),
        )


class DynamicFullContextBaseline:
    """Baseline C: Dynamic v2 KB + HITL rules, but stuffs ALL active scheme docs into context without caching."""

    SYSTEM_NAME = "baseline_c_dynamic_full_context"

    def __init__(self, dynamic_v2_store: DynamicKnowledgeStore) -> None:
        self.store = dynamic_v2_store
        self.triage = TriageRouterRole()
        self.verifier = ComplianceVerifierRole()

    def handle(self, req: QueryRequest) -> WorkflowResult:
        t0 = time.perf_counter()
        triage, triage_trace = self.triage.run(req)
        # Naive full-context strategy: pull ALL active documents in the entire
        # store for scoring/stuffing (no top-k truncation, no cache).
        all_active = self.store.active_documents(as_of_date=req.as_of_date)
        full_context_chars = sum(len(d.content) for d in all_active)

        retrieval = self.store.retrieve(
            req.query,
            as_of_date=req.as_of_date,
            jurisdiction=req.jurisdiction,
            scheme_id=req.scheme_id,
            top_k=max(len(all_active), 1),
            enforce_scope=True,
            use_version_resolution=True,
        )
        verification, verify_trace = self.verifier.run(req, triage, retrieval)

        if verification.action == "abstain":
            text = f"[ABSTAIN — {verification.reason_code}] No verified evidence found."
        elif verification.action == "escalate":
            cites = "\n".join(
                f"- [{c.versioned_id}]: {c.snippet}"
                for c in verification.accepted_citations
            )
            conflict_line = (
                f"Conflict detected: {', '.join(retrieval.conflicts_detected)}. "
                if retrieval.conflicts_detected
                else ""
            )
            text = f"[ESCALATED — {verification.reason_code}] {conflict_line}\n{cites}"
        else:
            text = "\n".join(
                f"According to [{c.versioned_id}]: {c.snippet}"
                for c in verification.accepted_citations
            )

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        return WorkflowResult(
            system_name=self.SYSTEM_NAME,
            implementation_disclosure="Baseline C: dynamic v2 full-context ablation (packs all active docs into context, no caching, no LLM).",
            request=asdict(req),
            kb_snapshot_version=self.store.snapshot_version,
            action=verification.action,
            reason_code=verification.reason_code,
            assigned_role=verification.hitl_queue if verification.requires_hitl and verification.hitl_queue else triage.assigned_role,
            requires_hitl=verification.requires_hitl,
            response_text=text,
            citations=list(verification.accepted_citations),
            conflicts_detected=list(retrieval.conflicts_detected),
            role_traces=[triage_trace, verify_trace],
            resource_metrics=ResourceMetrics(
                routing_tier="BASELINE_FULL_CONTEXT",
                cache_hit=False,
                docs_scanned=len(all_active),
                docs_selected=len(all_active),
                context_chars=full_context_chars,
                estimated_token_proxy=max(1, (len(req.query) + full_context_chars) // 4),
                external_llm_calls=0,
                optional_model_recommended=True,
                latency_ms=elapsed_ms,
            ),
        )
