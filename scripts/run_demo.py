#!/usr/bin/env python3
"""End-to-end reproducible demonstration of the Australian strata research prototype.

Demonstrates:
1. Initial grounded query on synthetic KB v1 (with citations & role trace).
2. Live dynamic knowledge update ingestion (v1 -> v2 supersession + conflict detection).
3. Re-running the exact same query to show updated citation & automatic cache invalidation.
4. Repeated routine query showing Tier-0 cache hit (resource efficiency).
5. Missing-evidence query triggering strict abstention (no fabrication).
6. Cross-jurisdiction scope isolation (QLD query refuses NSW SP-4040 rule).
7. Conflicting active bulletins triggering HITL escalation & recorded human review decision.
8. Honest hard-case example demonstrating a real limitation of lexical/rule matching.

Zero external dependencies. Zero network calls. Synthetic data only.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from strata_proto.hitl_queue import HITLReviewQueue  # noqa: E402
from strata_proto.knowledge_store import DynamicKnowledgeStore  # noqa: E402
from strata_proto.pipeline import StrataMultiRolePipeline  # noqa: E402
from strata_proto.schemas import QueryRequest  # noqa: E402


def main() -> int:
    data_dir = ROOT / "data"
    results_dir = ROOT / "results"
    results_dir.mkdir(parents=True, exist_ok=True)

    hitl_path = results_dir / "demo_hitl_queue.json"
    if hitl_path.exists():
        hitl_path.unlink()

    store = DynamicKnowledgeStore.from_json_files(data_dir / "synthetic_kb_v1.json")
    hitl_queue = HITLReviewQueue(hitl_path)
    pipeline = StrataMultiRolePipeline(store, hitl_queue=hitl_queue, enable_cache=True)

    transcript: list[dict[str, object]] = []

    def log_step(step_name: str, payload: dict[str, object]) -> None:
        transcript.append({"step": step_name, "result": payload})
        print(f"\n=== {step_name} ===")
        if "action" in payload:
            print(
                f"Snapshot={payload['kb_snapshot_version']} | Action={payload['action']} "
                f"| Reason={payload['reason_code']} | HITL={payload['requires_hitl']} "
                f"| Tier={payload['resource_metrics']['routing_tier']} "
                f"| Citations={[c['versioned_id'] for c in payload['citations']]}"
            )
            print(payload["response_text"])
        else:
            print(json.dumps(payload, indent=2, ensure_ascii=False))

    # Step 1: Query under v1
    ev_req = QueryRequest(
        query="Can a lot owner apply to install an electric vehicle EV charger in their exclusive-use basement car bay under By-Law 19?",
        jurisdiction="QLD",
        scheme_id="CTS-9001",
        as_of_date="2026-03-01",
        request_id="DEMO-01-V1",
    )
    res1 = pipeline.handle(ev_req)
    log_step("1. Query EV Charging under Static Snapshot v1", res1.to_dict())

    # Step 2: Apply dynamic knowledge update batch (v2)
    upd_summary = store.apply_update_file(data_dir / "synthetic_kb_updates_v2.json")
    log_step("2. Ingest Dynamic Knowledge Update Batch (v1 -> v2)", upd_summary.to_dict())

    # Step 3: Re-query identical EV charging question after v2 update
    ev_req_v2 = QueryRequest(
        query=ev_req.query,
        jurisdiction="QLD",
        scheme_id="CTS-9001",
        as_of_date="2026-03-01",
        request_id="DEMO-03-V2",
    )
    res3 = pipeline.handle(ev_req_v2)
    log_step("3. Same Query After v2 Update (Supersession + Cache Invalidation)", res3.to_dict())

    # Step 4: Repeat routine query to demonstrate Tier-0 Cache Hit
    res4 = pipeline.handle(ev_req_v2)
    log_step("4. Repeated Routine Query (Tier-0 Cache Hit, 0 Docs Scanned)", res4.to_dict())

    # Step 5: Missing evidence -> strict abstention
    abs_req = QueryRequest(
        query="How many kilograms of LPG gas cylinder can be stored for a balcony BBQ under CTS-9001 rules?",
        jurisdiction="QLD",
        scheme_id="CTS-9001",
        as_of_date="2026-03-01",
        request_id="DEMO-05-ABSTAIN",
    )
    res5 = pipeline.handle(abs_req)
    log_step("5. Missing Evidence Query (Abstain Without Fabrication)", res5.to_dict())

    # Step 6: Cross-jurisdiction scope isolation
    scope_req = QueryRequest(
        query="Does CTS-9001 in Queensland prohibit short-term Airbnb rental letting for investment lots?",
        jurisdiction="QLD",
        scheme_id="CTS-9001",
        as_of_date="2026-03-01",
        request_id="DEMO-06-SCOPE",
    )
    res6 = pipeline.handle(scope_req)
    log_step("6. Cross-Jurisdiction Guard (QLD Refuses NSW-Only Rule)", res6.to_dict())

    # Step 7: Conflicting active bulletins -> HITL escalation + simulated human review
    conflict_req = QueryRequest(
        query="Can I install rooftop solar panels on the common property roof with committee-only approval?",
        jurisdiction="QLD",
        scheme_id="CTS-9001",
        as_of_date="2026-03-01",
        request_id="DEMO-07-CONFLICT",
    )
    res7 = pipeline.handle(conflict_req)
    log_step("7. Conflicting Active Bulletins (HITL Escalation)", res7.to_dict())

    assert res7.review_id is not None
    reviewed = hitl_queue.record_decision(
        res7.review_id,
        decision="escalated_external",
        reviewer="Synthetic Principal Strata Manager",
        note="Confirmed contradiction between Solar-Draft-A and Solar-Draft-B; deferred to AGM general meeting motion.",
    )
    log_step("8. Recorded Human-in-the-Loop Review Decision", reviewed.to_dict())

    # Step 9: Honest failure / limitation showcase (semantic paraphrase mismatch)
    hard_req = QueryRequest(
        query="Can I bring my golden retriever into unit 4B and how long does the board get to decide?",
        jurisdiction="QLD",
        scheme_id="CTS-9001",
        as_of_date="2026-03-01",
        request_id="DEMO-09-LIMITATION",
    )
    res9 = pipeline.handle(hard_req)
    log_step("9. Honest Limitation Example (Vocabulary Mismatch Paraphrase)", res9.to_dict())

    out_path = results_dir / "demo_transcript.json"
    out_path.write_text(
        json.dumps(
            {
                "synthetic_data_notice": "SYNTHETIC_DATA_ONLY: Reproducible offline walkthrough output.",
                "implementation_disclosure": pipeline.implementation_disclosure,
                "steps": transcript,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print(f"\nDemo transcript saved to: {out_path}")
    print(f"HITL audit queue saved to: {hitl_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
