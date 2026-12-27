"""Data schemas for the synthetic Australian strata research prototype."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class KnowledgeDoc:
    """Single versioned policy, by-law, SOP, or committee bulletin."""

    doc_id: str
    version: int
    title: str
    jurisdiction: str
    scheme_id: str
    category: str
    effective_date: str
    status: str
    content: str
    source_ref: str
    risk_level: str = "low"
    supersedes: str | None = None
    conflict_group: str | None = None
    keywords: tuple[str, ...] = ()

    @property
    def versioned_id(self) -> str:
        return f"{self.doc_id}@v{self.version}"

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["versioned_id"] = self.versioned_id
        data["keywords"] = list(self.keywords)
        return data


@dataclass(frozen=True)
class Citation:
    """Verifiable provenance pointer to a retrieved synthetic knowledge document."""

    versioned_id: str
    doc_id: str
    version: int
    title: str
    effective_date: str
    jurisdiction: str
    scheme_id: str
    source_ref: str
    score: float
    matched_terms: tuple[str, ...]
    snippet: str
    supersedes: str | None = None
    conflict_group: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["matched_terms"] = list(self.matched_terms)
        return data


@dataclass(frozen=True)
class QueryRequest:
    """Incoming strata management inquiry or task ticket."""

    query: str
    jurisdiction: str = "QLD"
    scheme_id: str = "CTS-9001"
    as_of_date: str = "2026-03-01"
    requester_role: str = "lot_owner"
    request_id: str = ""


@dataclass(frozen=True)
class RoleTrace:
    """Audit record for one deterministic role stage in the workflow."""

    role_name: str
    implementation_type: str  # Explicitly labels rule-based / lexical / optional-model
    summary: str
    outputs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ResourceMetrics:
    """Resource efficiency proxy measurements per request."""

    routing_tier: str  # TIER_0_CACHE | TIER_1_COMPACT_LOCAL | TIER_2_ESCALATE_OR_OPTIONAL_MODEL
    cache_hit: bool
    docs_scanned: int
    docs_selected: int
    context_chars: int
    estimated_token_proxy: int
    external_llm_calls: int
    optional_model_recommended: bool
    latency_ms: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ReviewItem:
    """Human-in-the-loop (HITL) review ticket requiring human sign-off."""

    review_id: str
    created_at: str
    request_id: str
    jurisdiction: str
    scheme_id: str
    query: str
    assigned_queue: str
    priority: str
    escalation_reason: str
    draft_summary: str
    citations: list[dict[str, Any]]
    status: str = "pending_review"  # pending_review | approved | rejected | escalated_external
    reviewer: str | None = None
    review_note: str | None = None
    reviewed_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class WorkflowResult:
    """Structured output of the deterministic multi-role strata workflow."""

    system_name: str
    implementation_disclosure: str
    request: dict[str, Any]
    kb_snapshot_version: str
    action: str  # answer | abstain | escalate
    reason_code: str
    assigned_role: str
    requires_hitl: bool
    response_text: str
    citations: list[Citation]
    conflicts_detected: list[str]
    role_traces: list[RoleTrace]
    resource_metrics: ResourceMetrics
    review_id: str | None = None
    synthetic_data_notice: str = (
        "SYNTHETIC_DATA_ONLY: Prototype output generated over synthetic strata "
        "records using deterministic rules/retrieval. Not legal advice."
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "system_name": self.system_name,
            "implementation_disclosure": self.implementation_disclosure,
            "request": self.request,
            "kb_snapshot_version": self.kb_snapshot_version,
            "action": self.action,
            "reason_code": self.reason_code,
            "assigned_role": self.assigned_role,
            "requires_hitl": self.requires_hitl,
            "response_text": self.response_text,
            "citations": [c.to_dict() for c in self.citations],
            "conflicts_detected": list(self.conflicts_detected),
            "role_traces": [t.to_dict() for t in self.role_traces],
            "resource_metrics": self.resource_metrics.to_dict(),
            "review_id": self.review_id,
            "synthetic_data_notice": self.synthetic_data_notice,
        }
