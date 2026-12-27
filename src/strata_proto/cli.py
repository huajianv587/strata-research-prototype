"""Command-line interface for the Australian strata research prototype."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .evaluation import render_markdown_report, run_benchmark
from .hitl_queue import HITLReviewQueue
from .knowledge_store import DynamicKnowledgeStore
from .pipeline import StrataMultiRolePipeline
from .schemas import QueryRequest


def _default_root() -> Path:
    return Path(__file__).resolve().parents[2]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="strata-proto",
        description=(
            "Deterministic rule- & BM25-retrieval research prototype for "
            "Australian strata management (offline, synthetic data only)."
        ),
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=_default_root() / "data",
        help="Path to synthetic data directory.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # query command
    q_cmd = sub.add_parser("query", help="Run a single inquiry through the multi-role workflow.")
    q_cmd.add_argument("query_text", help="Inquiry text.")
    q_cmd.add_argument("--jurisdiction", default="QLD", help="Jurisdiction code (e.g., QLD, NSW, VIC).")
    q_cmd.add_argument("--scheme-id", default="CTS-9001", help="Synthetic scheme identifier.")
    q_cmd.add_argument("--as-of-date", default="2026-03-01", help="Effective date (YYYY-MM-DD).")
    q_cmd.add_argument(
        "--snapshot",
        choices=("v1", "v2"),
        default="v2",
        help="Load static v1 only or v1 + v2 dynamic updates.",
    )
    q_cmd.add_argument(
        "--hitl-queue",
        type=Path,
        default=None,
        help="Optional path to persist HITL review queue JSON.",
    )
    q_cmd.add_argument("--json", action="store_true", help="Output full structured JSON.")

    # evaluate command
    e_cmd = sub.add_parser("evaluate", help="Run full benchmark comparing baselines vs prototype.")
    e_cmd.add_argument(
        "--out-dir",
        type=Path,
        default=_default_root() / "results",
        help="Directory to write evaluation_report.json and evaluation_report.md.",
    )

    # review command
    r_cmd = sub.add_parser("review", help="Inspect or decide on a HITL review ticket.")
    r_cmd.add_argument("--hitl-queue", type=Path, required=True, help="Path to HITL queue JSON file.")
    r_cmd.add_argument("--list", action="store_true", help="List tickets in the HITL queue.")
    r_cmd.add_argument("--review-id", help="Review ticket ID to update.")
    r_cmd.add_argument(
        "--decision",
        choices=("approved", "rejected", "escalated_external"),
        help="Human reviewer decision.",
    )
    r_cmd.add_argument("--reviewer", default="Synthetic Strata Manager", help="Reviewer role/name.")
    r_cmd.add_argument("--note", default="", help="Audit note recorded with the decision.")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "query":
        v1 = args.data_dir / "synthetic_kb_v1.json"
        updates = [args.data_dir / "synthetic_kb_updates_v2.json"] if args.snapshot == "v2" else []
        store = DynamicKnowledgeStore.from_json_files(v1, updates)
        queue = HITLReviewQueue(args.hitl_queue) if args.hitl_queue else None
        pipe = StrataMultiRolePipeline(store, hitl_queue=queue)
        req = QueryRequest(
            query=args.query_text,
            jurisdiction=args.jurisdiction,
            scheme_id=args.scheme_id,
            as_of_date=args.as_of_date,
        )
        res = pipe.handle(req)
        if args.json:
            print(json.dumps(res.to_dict(), indent=2, ensure_ascii=False))
        else:
            print(f"System: {res.system_name} ({res.kb_snapshot_version})")
            print(f"Disclosure: {res.implementation_disclosure}")
            print(f"Action: {res.action} | Reason: {res.reason_code} | HITL: {res.requires_hitl}")
            print(f"Assigned Role: {res.assigned_role}")
            if res.review_id:
                print(f"HITL Review ID: {res.review_id}")
            print(f"Citations: {[c.versioned_id for c in res.citations]}")
            print("-" * 72)
            print(res.response_text)
        return 0

    if args.command == "evaluate":
        report = run_benchmark(args.data_dir)
        args.out_dir.mkdir(parents=True, exist_ok=True)
        json_path = args.out_dir / "evaluation_report.json"
        md_path = args.out_dir / "evaluation_report.md"
        json_path.write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        md_text = render_markdown_report(report)
        md_path.write_text(md_text, encoding="utf-8")
        print(md_text)
        print(f"Saved JSON report to: {json_path}")
        print(f"Saved Markdown report to: {md_path}")
        return 0

    if args.command == "review":
        queue = HITLReviewQueue(args.hitl_queue)
        if args.list:
            items = queue.list_items()
            print(json.dumps([i.to_dict() for i in items], indent=2, ensure_ascii=False))
            return 0
        if args.review_id and args.decision:
            updated = queue.record_decision(
                args.review_id,
                decision=args.decision,
                reviewer=args.reviewer,
                note=args.note,
            )
            print(json.dumps(updated.to_dict(), indent=2, ensure_ascii=False))
            return 0
        parser.error("Provide --list or both --review-id and --decision.")

    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
