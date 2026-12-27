#!/usr/bin/env python3
"""Run reproducible benchmark evaluation across baselines and the prototype."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from strata_proto.evaluation import render_markdown_report, run_benchmark  # noqa: E402


def main() -> int:
    data_dir = ROOT / "data"
    results_dir = ROOT / "results"
    results_dir.mkdir(parents=True, exist_ok=True)

    report = run_benchmark(data_dir)
    json_path = results_dir / "evaluation_report.json"
    md_path = results_dir / "evaluation_report.md"

    json_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    md_text = render_markdown_report(report)
    md_path.write_text(md_text, encoding="utf-8")

    print(md_text)
    print(f"Saved JSON report to: {json_path}")
    print(f"Saved Markdown report to: {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
