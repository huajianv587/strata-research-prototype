"""Deterministic multi-role workflow stages (rule- and retrieval-based simulation).

IMPORTANT DISCLOSURE:
Each role class below is a deterministic Python rule/retrieval module designed
to simulate role separation and human-in-the-loop governance in Australian
strata management. None of these classes are autonomous LLM agents.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .knowledge_store import DynamicKnowledgeStore, RetrievalOutput
from .model_interface import (
    DisabledModelAdapter,
    ModelSynthesisRequest,
    OptionalModelAdapter,
)
from .schemas import Citation, QueryRequest, RoleTrace


LEGAL_ADVICE_PATTERNS: tuple[str, ...] = (
    r"\blegal advice\b",
    r"\bsue\b",
    r"\blawsuit\b",
    r"\blitigat",
    r"\bqcat\b",
    r"\bncat\b",
    r"\bvcat\b",
    r"\btribunal\b",
    r"\bnegligence\b",
    r"\bcourt\b",
    r"\bsolicitor\b",
)

ENFORCEMENT_ACTION_PATTERNS: tuple[str, ...] = (
    r"\bissue\b.*\bcontravention notice\b",
    r"\bformal contravention notice\b",
    r"\bfine\b.*\blot\b",
    r"\bbreach notice\b",
)

HARDSHIP_WAIVER_PATTERNS: tuple[str, ...] = (
    r"\bhardship\b",
    r"\bwaiver\b",
    r"\bwaive\b.*\binterest\b",
    r"\bcustom payment plan\b",
    r"\brequest a waiver\b",
)

EXCESS_DISPUTE_PATTERNS: tuple[str, ...] = (
    r"\bdispute\b.*\bexcess\b",
    r"\bwho must pay\b.*\bexcess\b",
    r"\ballocation\b.*\bexcess\b",
)

EXPENDITURE_ACTION_PATTERNS: tuple[str, ...] = (
    r"\bapprove\b.*\b(work order|expenditure|quote|repair)\b",
    r"\bissue a work order\b",
    r"\bauthorise\b.*\baud\b",
    r"\bauthorize\b.*\baud\b",
)

AMOUNT_REGEX = re.compile(r"(?:aud|\$)\s*([0-9][0-9,]*(?:\.[0-9]+)?)", re.IGNORECASE)


@dataclass(frozen=True)
class TriageDecision:
    """Output of deterministic TriageRouterRole."""

    intent: str
    assigned_role: str
    risk_flags: tuple[str, ...]
    detected_amount_aud: float | None
    top_k: int
    recommended_tier: str


class TriageRouterRole:
    """Rule-based intake classifier, risk detector, and task router."""

    ROLE_NAME = "TriageRouterRole"
    IMPL_TYPE = "deterministic_rule_classifier"

    def run(self, req: QueryRequest) -> tuple[TriageDecision, RoleTrace]:
        q_lower = req.query.lower()
        risk_flags: list[str] = []

        if any(re.search(p, q_lower) for p in LEGAL_ADVICE_PATTERNS):
            risk_flags.append("LEGAL_ADVICE_OR_TRIBUNAL")
        if any(re.search(p, q_lower) for p in ENFORCEMENT_ACTION_PATTERNS):
            risk_flags.append("FORMAL_BYLAW_ENFORCEMENT")
        if any(re.search(p, q_lower) for p in HARDSHIP_WAIVER_PATTERNS):
            risk_flags.append("FINANCIAL_HARDSHIP_WAIVER")
        if any(re.search(p, q_lower) for p in EXCESS_DISPUTE_PATTERNS):
            risk_flags.append("INSURANCE_EXCESS_DISPUTE")
        if any(re.search(p, q_lower) for p in EXPENDITURE_ACTION_PATTERNS):
            risk_flags.append("EXPENDITURE_APPROVAL_ACTION")

        amount_aud: float | None = None
        match = AMOUNT_REGEX.search(req.query)
        if match:
            try:
                amount_aud = float(match.group(1).replace(",", ""))
            except ValueError:
                amount_aud = None

        # Deterministic intent & downstream specialist role mapping
        if "LEGAL_ADVICE_OR_TRIBUNAL" in risk_flags:
            intent = "legal_dispute"
            assigned_role = "Legal Counsel Referral / Principal Strata Manager"
        elif any(k in q_lower for k in ("levy", "levies", "spending", "expenditure", "budget", "quote", "waiver", "payment plan")):
            intent = "finance"
            assigned_role = "Strata Finance Coordinator"
        elif any(k in q_lower for k in ("leak", "pipe", "plumbing", "emergency", "repair", "after-hours", "burst", "maintenance")):
            intent = "maintenance"
            assigned_role = "Strata Maintenance Coordinator"
        elif any(k in q_lower for k in ("insurance", "excess", "claim", "flood", "storm", "carpet")):
            intent = "insurance"
            assigned_role = "Strata Insurance & Claims Officer"
        elif any(k in q_lower for k in ("pet", "dog", "cat", "ev", "charger", "smoking", "vaping", "airbnb", "short-term", "by-law", "bylaw")):
            intent = "by_law"
            assigned_role = "By-Law & Compliance Officer"
        elif any(k in q_lower for k in ("agm", "meeting", "proxy", "voting", "solar", "committee", "resolution")):
            intent = "governance"
            assigned_role = "Body Corporate Governance Officer"
        else:
            intent = "general"
            assigned_role = "Strata Front-Desk Triage"

        # Resource-efficient top_k sizing: compact top-2 for standard queries,
        # top-3 when multi-aspect (long query with amount or multiple clauses).
        is_complex = bool(risk_flags) or (len(req.query.split()) >= 22)
        top_k = 3 if is_complex else 2
        tier = (
            "TIER_2_ESCALATE_OR_OPTIONAL_MODEL"
            if risk_flags
            else "TIER_1_COMPACT_LOCAL"
        )

        decision = TriageDecision(
            intent=intent,
            assigned_role=assigned_role,
            risk_flags=tuple(risk_flags),
            detected_amount_aud=amount_aud,
            top_k=top_k,
            recommended_tier=tier,
        )
        trace = RoleTrace(
            role_name=self.ROLE_NAME,
            implementation_type=self.IMPL_TYPE,
            summary=(
                f"Classified intent={intent}, assigned_role='{assigned_role}', "
                f"risk_flags={list(risk_flags)}, top_k={top_k}."
            ),
            outputs={
                "intent": intent,
                "assigned_role": assigned_role,
                "risk_flags": list(risk_flags),
                "detected_amount_aud": amount_aud,
                "top_k": top_k,
            },
        )
        return decision, trace


class EvidenceRetrieverRole:
    """Version-aware lexical BM25 retriever strictly scoped to jurisdiction & scheme."""

    ROLE_NAME = "EvidenceRetrieverRole"
    IMPL_TYPE = "deterministic_bm25_lexical_retrieval"

    def run(
        self,
        store: DynamicKnowledgeStore,
        req: QueryRequest,
        top_k: int = 2,
    ) -> tuple[RetrievalOutput, RoleTrace]:
        retrieval = store.retrieve(
            req.query,
            as_of_date=req.as_of_date,
            jurisdiction=req.jurisdiction,
            scheme_id=req.scheme_id,
            top_k=top_k,
            enforce_scope=True,
            use_version_resolution=True,
        )
        trace = RoleTrace(
            role_name=self.ROLE_NAME,
            implementation_type=self.IMPL_TYPE,
            summary=(
                f"Scanned {retrieval.docs_scanned} active docs in scope "
                f"({req.jurisdiction}/{req.scheme_id} as of {req.as_of_date}); "
                f"retrieved {len(retrieval.citations)} citation(s), "
                f"top_score={retrieval.top_score}, "
                f"specific_overlap={retrieval.top_specific_overlap}, "
                f"conflicts={list(retrieval.conflicts_detected)}."
            ),
            outputs={
                "docs_scanned": retrieval.docs_scanned,
                "retrieved_ids": [c.versioned_id for c in retrieval.citations],
                "top_score": retrieval.top_score,
                "top_specific_overlap": retrieval.top_specific_overlap,
                "top_query_coverage": retrieval.top_query_coverage,
                "conflicts_detected": list(retrieval.conflicts_detected),
                "superseded_notes": list(retrieval.superseded_notes),
            },
        )
        return retrieval, trace


@dataclass(frozen=True)
class VerificationDecision:
    """Output of deterministic ComplianceVerifierRole."""

    action: str  # answer | abstain | escalate
    reason_code: str
    requires_hitl: bool
    hitl_queue: str | None
    hitl_priority: str
    accepted_citations: tuple[Citation, ...]
    optional_model_recommended: bool


class ComplianceVerifierRole:
    """Evidence-gating, conflict-checking, and HITL escalation policy verifier."""

    ROLE_NAME = "ComplianceVerifierRole"
    IMPL_TYPE = "deterministic_policy_gate"

    def __init__(
        self,
        min_bm25_score: float = 2.0,
        min_specific_overlap: int = 2,
        min_query_coverage: float = 0.22,
        committee_spend_trigger_aud: float = 5000.0,
    ) -> None:
        self.min_bm25_score = min_bm25_score
        self.min_specific_overlap = min_specific_overlap
        self.min_query_coverage = min_query_coverage
        self.committee_spend_trigger_aud = committee_spend_trigger_aud

    def run(
        self,
        req: QueryRequest,
        triage: TriageDecision,
        retrieval: RetrievalOutput,
    ) -> tuple[VerificationDecision, RoleTrace]:
        # 1. Legal advice / tribunal requests are ALWAYS escalated immediately.
        if "LEGAL_ADVICE_OR_TRIBUNAL" in triage.risk_flags:
            decision = VerificationDecision(
                action="escalate",
                reason_code="LEGAL_ADVICE_OUT_OF_SCOPE",
                requires_hitl=True,
                hitl_queue="Legal Referral & Principal Strata Manager",
                hitl_priority="high",
                accepted_citations=(),
                optional_model_recommended=False,
            )
            return decision, self._trace(decision)

        # 2. Scope check: zero documents exist for the requested jurisdiction/scheme.
        if retrieval.scope_doc_count == 0:
            decision = VerificationDecision(
                action="abstain",
                reason_code="JURISDICTION_OR_SCHEME_OUT_OF_SCOPE",
                requires_hitl=False,
                hitl_queue=None,
                hitl_priority="normal",
                accepted_citations=(),
                optional_model_recommended=False,
            )
            return decision, self._trace(decision)

        # 3. Conflict check: two or more active documents conflict on this topic.
        if retrieval.conflicts_detected:
            decision = VerificationDecision(
                action="escalate",
                reason_code="CONFLICTING_ACTIVE_EVIDENCE",
                requires_hitl=True,
                hitl_queue="Body Corporate Committee & Strata Manager",
                hitl_priority="high",
                accepted_citations=retrieval.citations,
                optional_model_recommended=True,
            )
            return decision, self._trace(decision)

        # 4. High-risk operational actions requiring HITL approval/review.
        high_risk_flags = {
            "FORMAL_BYLAW_ENFORCEMENT",
            "FINANCIAL_HARDSHIP_WAIVER",
            "INSURANCE_EXCESS_DISPUTE",
            "EXPENDITURE_APPROVAL_ACTION",
        }
        triggered_high_risk = [
            f for f in triage.risk_flags if f in high_risk_flags
        ]
        if triggered_high_risk:
            # Keep only citations that actually matched reasonably well
            relevant_cites = tuple(
                c for c in retrieval.citations if c.score >= 1.5
            )
            # Expenditure action check: escalate if explicit action requested
            # or amount exceeds threshold.
            if (
                triggered_high_risk == ["EXPENDITURE_APPROVAL_ACTION"]
                and triage.detected_amount_aud is not None
                and triage.detected_amount_aud <= self.committee_spend_trigger_aud
            ):
                queue_name = "Strata Manager Operational Approval"
                priority = "medium"
            else:
                queue_name = "Body Corporate Committee & Strata Manager"
                priority = "high"

            decision = VerificationDecision(
                action="escalate",
                reason_code=f"HITL_REQUIRED_{triggered_high_risk[0]}",
                requires_hitl=True,
                hitl_queue=queue_name,
                hitl_priority=priority,
                accepted_citations=relevant_cites,
                optional_model_recommended=True,
            )
            return decision, self._trace(decision)

        # 5. Evidence-sufficiency gate: prevent unsupported answers / hallucinations.
        # Filter citations to those that are close enough to the top hit.
        if (
            not retrieval.citations
            or retrieval.top_score < self.min_bm25_score
            or retrieval.top_specific_overlap < self.min_specific_overlap
            or retrieval.top_query_coverage < self.min_query_coverage
        ):
            # Flag optional_model_recommended when there was at least some weak
            # lexical signal (possible paraphrase / vocabulary mismatch).
            weak_signal = retrieval.top_score >= 0.8
            decision = VerificationDecision(
                action="abstain",
                reason_code="INSUFFICIENT_GROUNDED_EVIDENCE",
                requires_hitl=False,
                hitl_queue=None,
                hitl_priority="normal",
                accepted_citations=(),
                optional_model_recommended=weak_signal,
            )
            return decision, self._trace(decision)

        # Keep primary citation plus any secondary citation with strong relative score
        top_score = retrieval.citations[0].score
        accepted = [retrieval.citations[0]]
        for cite in retrieval.citations[1:]:
            if cite.score >= max(self.min_bm25_score, top_score * 0.55):
                accepted.append(cite)

        decision = VerificationDecision(
            action="answer",
            reason_code="GROUNDED_EVIDENCE_VERIFIED",
            requires_hitl=False,
            hitl_queue=None,
            hitl_priority="normal",
            accepted_citations=tuple(accepted),
            optional_model_recommended=len(accepted) > 1,
        )
        return decision, self._trace(decision)

    def _trace(self, decision: VerificationDecision) -> RoleTrace:
        return RoleTrace(
            role_name=self.ROLE_NAME,
            implementation_type=self.IMPL_TYPE,
            summary=(
                f"Decision={decision.action} ({decision.reason_code}), "
                f"requires_hitl={decision.requires_hitl}, "
                f"accepted_citations={[c.versioned_id for c in decision.accepted_citations]}."
            ),
            outputs={
                "action": decision.action,
                "reason_code": decision.reason_code,
                "requires_hitl": decision.requires_hitl,
                "hitl_queue": decision.hitl_queue,
                "accepted_citations": [
                    c.versioned_id for c in decision.accepted_citations
                ],
                "optional_model_recommended": decision.optional_model_recommended,
            },
        )


class ActionDrafterRole:
    """Deterministic template responder with inline citations (plus optional model hook)."""

    ROLE_NAME = "ActionDrafterRole"
    IMPL_TYPE = "deterministic_template_drafter"

    def __init__(self, model_adapter: OptionalModelAdapter | None = None) -> None:
        self.model_adapter = model_adapter or DisabledModelAdapter()

    def run(
        self,
        req: QueryRequest,
        triage: TriageDecision,
        verification: VerificationDecision,
        retrieval: RetrievalOutput,
    ) -> tuple[str, int, RoleTrace]:
        external_calls = 0

        if verification.action == "abstain":
            text = (
                f"[ABSTAIN — {verification.reason_code}] "
                f"No sufficient verified evidence was found in the active synthetic knowledge base "
                f"for {req.jurisdiction}/{req.scheme_id} (as of {req.as_of_date}). "
                f"This deterministic prototype refuses to speculate. "
                f"Recommended next step: refer the inquiry to '{triage.assigned_role}' "
                f"to check scheme-specific records or statutory sources."
            )
            trace = RoleTrace(
                role_name=self.ROLE_NAME,
                implementation_type=self.IMPL_TYPE,
                summary="Drafted structured abstention response due to missing/out-of-scope evidence.",
                outputs={"used_external_model": False, "response_chars": len(text)},
            )
            return text, external_calls, trace

        if verification.action == "escalate":
            cite_block = ""
            if verification.accepted_citations:
                lines = [
                    f"- [{c.versioned_id}] ({c.title}, effective {c.effective_date}): {c.snippet}"
                    for c in verification.accepted_citations
                ]
                cite_block = "\nRelevant retrieved records:\n" + "\n".join(lines)
            conflict_note = ""
            if retrieval.conflicts_detected:
                conflict_note = (
                    f"\nDetected active document conflict group(s): "
                    f"{', '.join(retrieval.conflicts_detected)}. "
                    f"Automatic resolution is blocked; human governance review is required."
                )
            text = (
                f"[ESCALATED FOR HUMAN REVIEW — {verification.reason_code}] "
                f"This request cannot be autonomously executed or decided by the prototype. "
                f"Routed to human review queue: '{verification.hitl_queue}' "
                f"(priority: {verification.hitl_priority})."
                f"{conflict_note}{cite_block}\n"
                f"Note: Synthetic workflow brief only; does not constitute legal or financial advice."
            )
            trace = RoleTrace(
                role_name=self.ROLE_NAME,
                implementation_type=self.IMPL_TYPE,
                summary=f"Drafted HITL escalation brief for queue '{verification.hitl_queue}'.",
                outputs={"used_external_model": False, "response_chars": len(text)},
            )
            return text, external_calls, trace

        # Action == "answer": optionally invoke user-supplied external model adapter
        if self.model_adapter.is_enabled:
            model_resp = self.model_adapter.synthesize(
                ModelSynthesisRequest(
                    query=req.query,
                    jurisdiction=req.jurisdiction,
                    scheme_id=req.scheme_id,
                    citations=verification.accepted_citations,
                )
            )
            if model_resp.used_external_model and model_resp.text:
                external_calls = 1
                trace = RoleTrace(
                    role_name=self.ROLE_NAME,
                    implementation_type=f"optional_model_adapter:{model_resp.provider_name}",
                    summary="Drafted citation-grounded answer via explicitly enabled optional model adapter.",
                    outputs={
                        "used_external_model": True,
                        "provider": model_resp.provider_name,
                        "response_chars": len(model_resp.text),
                    },
                )
                return model_resp.text, external_calls, trace

        # Default deterministic grounded response with explicit citations and provenance
        parts: list[str] = [
            f"[GROUNDED ANSWER — {req.jurisdiction}/{req.scheme_id} as of {req.as_of_date}]"
        ]
        for cite in verification.accepted_citations:
            sup_note = (
                f" (supersedes {cite.supersedes})" if cite.supersedes else ""
            )
            parts.append(
                f"According to [{cite.versioned_id}] ({cite.title}, effective "
                f"{cite.effective_date}{sup_note}): {cite.snippet}"
            )
        parts.append(
            f"Assigned operational role: {triage.assigned_role}. "
            f"Sources: {', '.join(c.source_ref for c in verification.accepted_citations)}."
        )
        text = "\n".join(parts)
        trace = RoleTrace(
            role_name=self.ROLE_NAME,
            implementation_type=self.IMPL_TYPE,
            summary=(
                f"Drafted deterministic grounded response citing "
                f"{[c.versioned_id for c in verification.accepted_citations]}."
            ),
            outputs={"used_external_model": False, "response_chars": len(text)},
        )
        return text, external_calls, trace
