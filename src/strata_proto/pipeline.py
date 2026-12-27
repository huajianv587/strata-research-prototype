"""End-to-end deterministic multi-role strata management workflow pipeline."""

from __future__ import annotations

import re
import time
import uuid
from dataclasses import asdict
from typing import Any

from .hitl_queue import HITLReviewQueue
from .knowledge_store import DynamicKnowledgeStore
from .model_interface import DisabledModelAdapter, OptionalModelAdapter
from .roles import (
    ActionDrafterRole,
    ComplianceVerifierRole,
    EvidenceRetrieverRole,
    TriageRouterRole,
)
from .schemas import QueryRequest, ResourceMetrics, RoleTrace, WorkflowResult


class StrataMultiRolePipeline:
    """Orchestrates deterministic multi-role routing, dynamic KB retrieval,
    evidence-gated abstention/escalation, HITL queuing, and resource tracking.

    Note: By default (`DisabledModelAdapter`), this pipeline is strictly a
    deterministic rule- and BM25-retrieval workflow simulation with zero LLM
    or network calls.
    """

    SYSTEM_NAME = "dynamic_hitl_tiered_prototype"

    def __init__(
        self,
        store: DynamicKnowledgeStore,
        hitl_queue: HITLReviewQueue | None = None,
        model_adapter: OptionalModelAdapter | None = None,
        enable_cache: bool = True,
    ) -> None:
        self.store = store
        self.hitl_queue = hitl_queue
        self.model_adapter = model_adapter or DisabledModelAdapter()
        self.enable_cache = enable_cache

        self.triage_role = TriageRouterRole()
        self.retriever_role = EvidenceRetrieverRole()
        self.verifier_role = ComplianceVerifierRole()
        self.drafter_role = ActionDrafterRole(model_adapter=self.model_adapter)

        # Cache is strictly keyed by `store.revision`, so dynamic KB updates
        # automatically invalidate stale cached answers!
        self._cache: dict[tuple[int, str, str, str, str], WorkflowResult] = {}

    @property
    def implementation_disclosure(self) -> str:
        if self.model_adapter.is_enabled:
            return (
                f"Rule/BM25 workflow with explicitly enabled optional adapter "
                f"({self.model_adapter.provider_name})."
            )
        return (
            "Deterministic rule-based & BM25 lexical-retrieval multi-role "
            "simulation (no LLM connected; zero external network calls)."
        )

    @staticmethod
    def _normalize_query(query: str) -> str:
        return re.sub(r"\s+", " ", query.strip().lower())

    def handle(self, req: QueryRequest) -> WorkflowResult:
        t0 = time.perf_counter()
        request_id = req.request_id or f"REQ-{uuid.uuid4().hex[:8].upper()}"
        req_dict: dict[str, Any] = asdict(req)
        req_dict["request_id"] = request_id

        cache_key = (
            self.store.revision,
            req.jurisdiction.upper(),
            req.scheme_id.upper(),
            req.as_of_date,
            self._normalize_query(req.query),
        )
        if self.enable_cache and cache_key in self._cache:
            cached = self._cache[cache_key]
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            cache_trace = RoleTrace(
                role_name="DeterministicCacheLayer",
                implementation_type="revision_keyed_exact_cache",
                summary=(
                    f"Cache hit for KB revision {self.store.revision} "
                    f"(snapshot {self.store.snapshot_version}); skipped retrieval scan."
                ),
                outputs={"kb_revision": self.store.revision},
            )
            return WorkflowResult(
                system_name=self.SYSTEM_NAME,
                implementation_disclosure=self.implementation_disclosure,
                request=req_dict,
                kb_snapshot_version=self.store.snapshot_version,
                action=cached.action,
                reason_code=cached.reason_code,
                assigned_role=cached.assigned_role,
                requires_hitl=cached.requires_hitl,
                response_text=cached.response_text,
                citations=list(cached.citations),
                conflicts_detected=list(cached.conflicts_detected),
                role_traces=[cache_trace],
                resource_metrics=ResourceMetrics(
                    routing_tier="TIER_0_CACHE",
                    cache_hit=True,
                    docs_scanned=0,
                    docs_selected=len(cached.citations),
                    context_chars=0,
                    estimated_token_proxy=0,
                    external_llm_calls=0,
                    optional_model_recommended=False,
                    latency_ms=elapsed_ms,
                ),
                review_id=cached.review_id,
            )

        traces: list[RoleTrace] = []

        # Stage 1: Triage & Routing
        triage, triage_trace = self.triage_role.run(req)
        traces.append(triage_trace)

        # Stage 2: Scoped Dynamic Knowledge Retrieval
        retrieval, retrieval_trace = self.retriever_role.run(
            self.store, req, top_k=triage.top_k
        )
        traces.append(retrieval_trace)

        # Stage 3: Evidence & Compliance Verification
        verification, verify_trace = self.verifier_role.run(
            req, triage, retrieval
        )
        traces.append(verify_trace)

        # Stage 4: Action / Response Drafting
        response_text, external_calls, draft_trace = self.drafter_role.run(
            req, triage, verification, retrieval
        )
        traces.append(draft_trace)

        # Stage 5: Human-in-the-Loop Gate
        review_id: str | None = None
        if verification.requires_hitl:
            if self.hitl_queue is not None:
                item = self.hitl_queue.enqueue(
                    request_id=request_id,
                    jurisdiction=req.jurisdiction,
                    scheme_id=req.scheme_id,
                    query=req.query,
                    assigned_queue=verification.hitl_queue or triage.assigned_role,
                    priority=verification.hitl_priority,
                    escalation_reason=verification.reason_code,
                    draft_summary=response_text,
                    citations=[c.to_dict() for c in verification.accepted_citations],
                )
                review_id = item.review_id
                hitl_summary = (
                    f"Enqueued HITL review ticket {review_id} in queue "
                    f"'{item.assigned_queue}' (status={item.status})."
                )
            else:
                review_id = f"HITL-EPHEMERAL-{request_id[-6:]}"
                hitl_summary = (
                    f"Flagged for HITL review ({review_id}) in queue "
                    f"'{verification.hitl_queue}' (no persistent queue attached)."
                )
            traces.append(
                RoleTrace(
                    role_name="HumanReviewGateRole",
                    implementation_type="deterministic_hitl_gate",
                    summary=hitl_summary,
                    outputs={
                        "review_id": review_id,
                        "assigned_queue": verification.hitl_queue,
                        "priority": verification.hitl_priority,
                    },
                )
            )

        # Resource efficiency accounting
        context_chars = sum(len(c.snippet) for c in verification.accepted_citations)
        token_proxy = max(1, (len(req.query) + context_chars) // 4) if context_chars else max(1, len(req.query) // 4)
        routing_tier = (
            "TIER_2_ESCALATE_OR_OPTIONAL_MODEL"
            if (verification.requires_hitl or external_calls > 0)
            else "TIER_1_COMPACT_LOCAL"
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        result = WorkflowResult(
            system_name=self.SYSTEM_NAME,
            implementation_disclosure=self.implementation_disclosure,
            request=req_dict,
            kb_snapshot_version=self.store.snapshot_version,
            action=verification.action,
            reason_code=verification.reason_code,
            assigned_role=verification.hitl_queue if verification.requires_hitl and verification.hitl_queue else triage.assigned_role,
            requires_hitl=verification.requires_hitl,
            response_text=response_text,
            citations=list(verification.accepted_citations),
            conflicts_detected=list(retrieval.conflicts_detected),
            role_traces=traces,
            resource_metrics=ResourceMetrics(
                routing_tier=routing_tier,
                cache_hit=False,
                docs_scanned=retrieval.docs_scanned,
                docs_selected=len(verification.accepted_citations),
                context_chars=context_chars,
                estimated_token_proxy=token_proxy,
                external_llm_calls=external_calls,
                optional_model_recommended=verification.optional_model_recommended,
                latency_ms=elapsed_ms,
            ),
            review_id=review_id,
        )

        # Cache only non-HITL grounded answers/abstentions so escalations always
        # generate fresh human audit tickets.
        if self.enable_cache and not verification.requires_hitl:
            self._cache[cache_key] = result

        return result
