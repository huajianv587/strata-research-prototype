"""Reproducible benchmark evaluation harness for baselines vs prototype."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from .baselines import (
    DynamicFullContextBaseline,
    StaticBM25CitedBaseline,
    StaticKeywordBaseline,
)
from .knowledge_store import DynamicKnowledgeStore
from .pipeline import StrataMultiRolePipeline
from .schemas import QueryRequest, WorkflowResult


class StrataSystem(Protocol):
    SYSTEM_NAME: str

    def handle(self, req: QueryRequest) -> WorkflowResult:
        ...


@dataclass(frozen=True)
class CaseEvaluation:
    case_id: str
    category: str
    query: str
    expected_action: str
    actual_action: str
    expected_hitl: bool
    actual_hitl: bool
    expected_doc_ids: tuple[str, ...]
    actual_doc_ids: tuple[str, ...]
    action_pass: bool
    hitl_pass: bool
    citation_pass: bool
    facts_pass: bool
    stale_violation: bool
    passed: bool
    failure_reasons: tuple[str, ...]
    context_chars: int
    token_proxy: int
    docs_scanned: int
    docs_selected: int
    latency_ms: float
    optional_model_recommended: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "category": self.category,
            "query": self.query,
            "expected_action": self.expected_action,
            "actual_action": self.actual_action,
            "expected_hitl": self.expected_hitl,
            "actual_hitl": self.actual_hitl,
            "expected_doc_ids": list(self.expected_doc_ids),
            "actual_doc_ids": list(self.actual_doc_ids),
            "action_pass": self.action_pass,
            "hitl_pass": self.hitl_pass,
            "citation_pass": self.citation_pass,
            "facts_pass": self.facts_pass,
            "stale_violation": self.stale_violation,
            "passed": self.passed,
            "failure_reasons": list(self.failure_reasons),
            "context_chars": self.context_chars,
            "token_proxy": self.token_proxy,
            "docs_scanned": self.docs_scanned,
            "docs_selected": self.docs_selected,
            "latency_ms": self.latency_ms,
            "optional_model_recommended": self.optional_model_recommended,
        }


def evaluate_case(case: dict[str, Any], result: WorkflowResult) -> CaseEvaluation:
    expected_action = case["expected_action"]
    expected_hitl = bool(case["expected_hitl"])
    expected_docs = tuple(case.get("expected_doc_ids", []))
    required_facts = case.get("required_facts", [])
    forbidden_facts = case.get("forbidden_facts", [])

    actual_docs = tuple(c.versioned_id for c in result.citations)
    response_lower = result.response_text.lower()

    failure_reasons: list[str] = []

    action_pass = result.action == expected_action
    if not action_pass:
        failure_reasons.append(
            f"action mismatch: expected '{expected_action}', got '{result.action}' ({result.reason_code})"
        )

    hitl_pass = result.requires_hitl == expected_hitl
    if not hitl_pass:
        failure_reasons.append(
            f"HITL mismatch: expected requires_hitl={expected_hitl}, got {result.requires_hitl}"
        )

    if expected_docs:
        missing_docs = [d for d in expected_docs if d not in actual_docs]
        citation_pass = len(missing_docs) == 0
        if not citation_pass:
            failure_reasons.append(
                f"missing expected citation(s): {missing_docs}; got {list(actual_docs)}"
            )
    else:
        # When no documents should be cited (e.g., abstain or legal-advice out of scope)
        citation_pass = len(actual_docs) == 0
        if not citation_pass:
            failure_reasons.append(
                f"expected no citations, got {list(actual_docs)}"
            )

    missing_facts = [
        f for f in required_facts if f.lower() not in response_lower
    ]
    present_forbidden = [
        f for f in forbidden_facts if f.lower() in response_lower
    ]
    facts_pass = (not missing_facts) and (not present_forbidden)
    if missing_facts:
        failure_reasons.append(f"missing required fact(s): {missing_facts}")
    if present_forbidden:
        failure_reasons.append(f"contained forbidden/stale fact(s): {present_forbidden}")

    # Track whether a dynamic_update_v2 case used stale v1 facts or citations
    stale_violation = False
    if case["category"] == "dynamic_update_v2":
        if present_forbidden or any(d.endswith("@v1") for d in actual_docs):
            stale_violation = True

    passed = action_pass and hitl_pass and citation_pass and facts_pass
    rm = result.resource_metrics
    return CaseEvaluation(
        case_id=case["case_id"],
        category=case["category"],
        query=case["query"],
        expected_action=expected_action,
        actual_action=result.action,
        expected_hitl=expected_hitl,
        actual_hitl=result.requires_hitl,
        expected_doc_ids=expected_docs,
        actual_doc_ids=actual_docs,
        action_pass=action_pass,
        hitl_pass=hitl_pass,
        citation_pass=citation_pass,
        facts_pass=facts_pass,
        stale_violation=stale_violation,
        passed=passed,
        failure_reasons=tuple(failure_reasons),
        context_chars=rm.context_chars,
        token_proxy=rm.estimated_token_proxy,
        docs_scanned=rm.docs_scanned,
        docs_selected=rm.docs_selected,
        latency_ms=rm.latency_ms,
        optional_model_recommended=rm.optional_model_recommended,
    )


def summarize_system(
    system_name: str,
    disclosure: str,
    case_evals: list[CaseEvaluation],
) -> dict[str, Any]:
    total = len(case_evals)
    passed = sum(1 for e in case_evals if e.passed)

    categories: dict[str, list[CaseEvaluation]] = {}
    for ev in case_evals:
        categories.setdefault(ev.category, []).append(ev)

    per_category: dict[str, dict[str, Any]] = {}
    for cat, items in categories.items():
        cat_pass = sum(1 for i in items if i.passed)
        per_category[cat] = {
            "passed": cat_pass,
            "total": len(items),
            "pass_rate": round(cat_pass / len(items), 4),
        }

    # Unsupported answer rate on cases where abstention is required
    abstain_cases = [
        e for e in case_evals if e.expected_action == "abstain"
    ]
    false_answers_on_abstain = sum(
        1 for e in abstain_cases if e.actual_action == "answer"
    )
    unsupported_answer_rate = round(
        false_answers_on_abstain / max(len(abstain_cases), 1), 4
    )

    stale_violations = sum(1 for e in case_evals if e.stale_violation)

    mean_context_chars = round(
        sum(e.context_chars for e in case_evals) / max(total, 1), 1
    )
    mean_token_proxy = round(
        sum(e.token_proxy for e in case_evals) / max(total, 1), 1
    )
    mean_docs_scanned = round(
        sum(e.docs_scanned for e in case_evals) / max(total, 1), 2
    )
    mean_docs_selected = round(
        sum(e.docs_selected for e in case_evals) / max(total, 1), 2
    )
    mean_latency_ms = round(
        sum(e.latency_ms for e in case_evals) / max(total, 1), 3
    )
    opt_model_rate = round(
        sum(1 for e in case_evals if e.optional_model_recommended) / max(total, 1), 4
    )

    failures = [e.to_dict() for e in case_evals if not e.passed]

    return {
        "system_name": system_name,
        "implementation_disclosure": disclosure,
        "overall": {
            "passed": passed,
            "total": total,
            "pass_rate": round(passed / max(total, 1), 4),
            "action_accuracy": round(
                sum(1 for e in case_evals if e.action_pass) / max(total, 1), 4
            ),
            "hitl_accuracy": round(
                sum(1 for e in case_evals if e.hitl_pass) / max(total, 1), 4
            ),
            "citation_accuracy": round(
                sum(1 for e in case_evals if e.citation_pass) / max(total, 1), 4
            ),
            "fact_grounding_accuracy": round(
                sum(1 for e in case_evals if e.facts_pass) / max(total, 1), 4
            ),
            "unsupported_answer_rate": unsupported_answer_rate,
            "stale_v1_violations_on_v2_cases": stale_violations,
        },
        "per_category": per_category,
        "resource_efficiency": {
            "mean_docs_scanned": mean_docs_scanned,
            "mean_docs_selected": mean_docs_selected,
            "mean_context_chars": mean_context_chars,
            "mean_estimated_token_proxy": mean_token_proxy,
            "mean_latency_ms": mean_latency_ms,
            "optional_model_recommended_rate": opt_model_rate,
        },
        "failure_count": len(failures),
        "failures": failures,
    }


def run_benchmark(data_dir: str | Path) -> dict[str, Any]:
    """Run all baselines and the prototype on the synthetic benchmark."""
    data_path = Path(data_dir)
    v1_path = data_path / "synthetic_kb_v1.json"
    v2_path = data_path / "synthetic_kb_updates_v2.json"
    bench_path = data_path / "eval_benchmark.json"

    benchmark = json.loads(bench_path.read_text(encoding="utf-8"))
    as_of_date = benchmark["benchmark_metadata"]["as_of_date"]
    cases = benchmark["cases"]

    static_store = DynamicKnowledgeStore.from_json_files(v1_path)
    dynamic_store = DynamicKnowledgeStore.from_json_files(v1_path, [v2_path])

    systems: list[StrataSystem] = [
        StaticKeywordBaseline(static_store),
        StaticBM25CitedBaseline(static_store),
        DynamicFullContextBaseline(dynamic_store),
        StrataMultiRolePipeline(dynamic_store, hitl_queue=None, enable_cache=True),
    ]

    system_reports: list[dict[str, Any]] = []
    for sys in systems:
        evals: list[CaseEvaluation] = []
        disclosure = ""
        for case in cases:
            req = QueryRequest(
                query=case["query"],
                jurisdiction=case["jurisdiction"],
                scheme_id=case["scheme_id"],
                as_of_date=as_of_date,
                request_id=case["case_id"],
            )
            res = sys.handle(req)
            disclosure = res.implementation_disclosure
            evals.append(evaluate_case(case, res))
        system_reports.append(
            summarize_system(sys.SYSTEM_NAME, disclosure, evals)
        )

    # Repeated-workload resource test: replay the 12 routine grounded + v2 cases
    # once more on the prototype (with cache enabled) vs DynamicFullContextBaseline
    # to verify revision-keyed Tier-0 cache efficiency.
    routine_cases = [
        c for c in cases if c["category"] in ("grounded_stable", "dynamic_update_v2")
    ]
    proto_for_cache = StrataMultiRolePipeline(
        dynamic_store, hitl_queue=None, enable_cache=True
    )
    cold_tokens = 0
    warm_tokens = 0
    warm_cache_hits = 0
    for c in routine_cases:
        req = QueryRequest(
            query=c["query"],
            jurisdiction=c["jurisdiction"],
            scheme_id=c["scheme_id"],
            as_of_date=as_of_date,
            request_id=c["case_id"],
        )
        cold_res = proto_for_cache.handle(req)
        cold_tokens += cold_res.resource_metrics.estimated_token_proxy
    for c in routine_cases:
        req = QueryRequest(
            query=c["query"],
            jurisdiction=c["jurisdiction"],
            scheme_id=c["scheme_id"],
            as_of_date=as_of_date,
            request_id=c["case_id"],
        )
        warm_res = proto_for_cache.handle(req)
        warm_tokens += warm_res.resource_metrics.estimated_token_proxy
        if warm_res.resource_metrics.cache_hit:
            warm_cache_hits += 1

    # Also verify cache invalidation when a dynamic update occurs
    invalidation_store = DynamicKnowledgeStore.from_json_files(v1_path)
    inv_pipe = StrataMultiRolePipeline(invalidation_store, enable_cache=True)
    pet_req = QueryRequest(
        query="How many calendar days does the body corporate committee have to respond to a written pet application under By-Law 11?",
        jurisdiction="QLD",
        scheme_id="CTS-9001",
        as_of_date="2026-03-01",
    )
    res_v1_cold = inv_pipe.handle(pet_req)
    res_v1_warm = inv_pipe.handle(pet_req)
    invalidation_store.apply_update_file(v2_path)
    res_v2_after_update = inv_pipe.handle(pet_req)

    return {
        "benchmark_metadata": benchmark["benchmark_metadata"],
        "honesty_disclosure": (
            "All evaluated systems are deterministic Python rule/BM25 implementations "
            "run offline over explicitly synthetic Australian strata records. "
            "No LLM was trained or invoked during this evaluation. "
            "Note: This 30-case synthetic suite is a development benchmark that was "
            "inspected and adjusted during debugging, NOT an independent held-out test set. "
            "Efficiency metrics (context chars, token proxy, local latency) are proxy "
            "indicators, not measured LLM token usage or inference energy."
        ),
        "systems": system_reports,
        "cache_and_invalidation_check": {
            "routine_cases_count": len(routine_cases),
            "cold_pass_total_token_proxy": cold_tokens,
            "warm_pass_total_token_proxy": warm_tokens,
            "warm_pass_cache_hits": warm_cache_hits,
            "v1_cold_citation": [c.versioned_id for c in res_v1_cold.citations],
            "v1_warm_cache_hit": res_v1_warm.resource_metrics.cache_hit,
            "post_v2_update_cache_hit": res_v2_after_update.resource_metrics.cache_hit,
            "post_v2_update_citation": [
                c.versioned_id for c in res_v2_after_update.citations
            ],
        },
    }


def render_markdown_report(report: dict[str, Any]) -> str:
    """Format the evaluation dictionary as a clear, reproducible Markdown report."""
    lines: list[str] = [
        "# Evaluation Report (Synthetic Australian Strata Benchmark)",
        "",
        "> **Disclosure**: " + report["honesty_disclosure"],
        "",
        f"- Benchmark ID: `{report['benchmark_metadata']['benchmark_id']}`",
        f"- Evaluation date (`as_of_date`): `{report['benchmark_metadata']['as_of_date']}`",
        f"- Total synthetic cases: `{report['benchmark_metadata']['total_cases']}`",
        "",
        "## 1. Overall Comparison Across Baselines and Prototype",
        "",
        "| System | Overall Pass | Action Acc | HITL Acc | Citation Acc | Fact Grounding | Unsupported Answer Rate | Stale v1 Violations (on v2) | Mean Context Chars | Mean Token Proxy | Mean Latency (ms) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for s in report["systems"]:
        o = s["overall"]
        r = s["resource_efficiency"]
        lines.append(
            f"| `{s['system_name']}` | "
            f"{o['passed']}/{o['total']} ({o['pass_rate']*100:.1f}%) | "
            f"{o['action_accuracy']*100:.1f}% | "
            f"{o['hitl_accuracy']*100:.1f}% | "
            f"{o['citation_accuracy']*100:.1f}% | "
            f"{o['fact_grounding_accuracy']*100:.1f}% | "
            f"{o['unsupported_answer_rate']*100:.1f}% | "
            f"{o['stale_v1_violations_on_v2_cases']} | "
            f"{r['mean_context_chars']} | "
            f"{r['mean_estimated_token_proxy']} | "
            f"{r['mean_latency_ms']} |"
        )

    lines.extend([
        "",
        "## 2. Per-Category Pass Rates",
        "",
        "| Category | " + " | ".join(f"`{s['system_name']}`" for s in report["systems"]) + " |",
        "| --- | " + " | ".join("---:" for _ in report["systems"]) + " |",
    ])
    for cat in report["benchmark_metadata"]["categories"]:
        row = [f"`{cat}`"]
        for s in report["systems"]:
            c = s["per_category"].get(cat, {"passed": 0, "total": 0, "pass_rate": 0.0})
            row.append(f"{c['passed']}/{c['total']} ({c['pass_rate']*100:.0f}%)")
        lines.append("| " + " | ".join(row) + " |")

    cc = report["cache_and_invalidation_check"]
    lines.extend([
        "",
        "## 3. Tier-0 Revision-Keyed Cache & Dynamic Invalidation Check",
        "",
        f"- Routine queries replayed: `{cc['routine_cases_count']}`",
        f"- Cold pass total token-proxy: `{cc['cold_pass_total_token_proxy']}` -> Warm pass total token-proxy: `{cc['warm_pass_total_token_proxy']}` (cache hits: `{cc['warm_pass_cache_hits']}/{cc['routine_cases_count']}`)",
        f"- Dynamic cache invalidation test (By-Law 11 Pets): v1 cold cited `{cc['v1_cold_citation']}`, v1 warm cache hit=`{cc['v1_warm_cache_hit']}`, after v2 update cache hit=`{cc['post_v2_update_cache_hit']}` and immediately cited `{cc['post_v2_update_citation']}`.",
        "",
        "## 4. Recorded Prototype Failures (Honest Error Analysis)",
        "",
    ])

    proto = report["systems"][-1]
    if not proto["failures"]:
        lines.append("No prototype failures recorded.")
    else:
        lines.append(
            f"The prototype (`{proto['system_name']}`) failed **{proto['failure_count']}/{proto['overall']['total']}** cases:"
        )
        lines.append("")
        for f in proto["failures"]:
            lines.append(f"### `{f['case_id']}` (`{f['category']}`)")
            lines.append(f"- **Query**: {f['query']}")
            lines.append(
                f"- **Expected**: action=`{f['expected_action']}`, HITL=`{f['expected_hitl']}`, citations=`{f['expected_doc_ids']}`"
            )
            lines.append(
                f"- **Actual**: action=`{f['actual_action']}`, HITL=`{f['actual_hitl']}`, citations=`{f['actual_doc_ids']}`"
            )
            lines.append("- **Failure reasons**: " + "; ".join(f["failure_reasons"]))
            lines.append("")

    return "\n".join(lines) + "\n"
