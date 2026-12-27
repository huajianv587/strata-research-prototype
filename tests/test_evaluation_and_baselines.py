"""Integration tests for baselines, reproducible evaluation, and CLI."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from strata_proto.evaluation import run_benchmark  # noqa: E402


class TestEvaluationAndCLI(unittest.TestCase):
    def test_benchmark_reproducible_and_prototype_beats_static_baselines(self) -> None:
        report = run_benchmark(ROOT / "data")
        by_name = {s["system_name"]: s for s in report["systems"]}

        base_a = by_name["baseline_a_static_keyword"]
        base_b = by_name["baseline_b_static_bm25_cited"]
        base_c = by_name["baseline_c_dynamic_full_context"]
        proto = by_name["dynamic_hitl_tiered_prototype"]

        # Prototype must beat static baselines overall and have 0 stale v1 violations
        self.assertGreater(
            proto["overall"]["pass_rate"], base_a["overall"]["pass_rate"]
        )
        self.assertGreater(
            proto["overall"]["pass_rate"], base_b["overall"]["pass_rate"]
        )
        self.assertEqual(proto["overall"]["stale_v1_violations_on_v2_cases"], 0)
        self.assertGreater(base_b["overall"]["stale_v1_violations_on_v2_cases"], 0)

        # Prototype must have 0% unsupported answers on missing/out-of-scope queries
        self.assertEqual(proto["overall"]["unsupported_answer_rate"], 0.0)
        self.assertEqual(base_a["overall"]["unsupported_answer_rate"], 1.0)

        # Resource efficiency: prototype must use far less context than full-context baseline C
        self.assertLess(
            proto["resource_efficiency"]["mean_context_chars"],
            base_c["resource_efficiency"]["mean_context_chars"] * 0.25,
        )

        # Cache & dynamic invalidation check must pass
        cc = report["cache_and_invalidation_check"]
        self.assertEqual(cc["warm_pass_cache_hits"], cc["routine_cases_count"])
        self.assertTrue(cc["v1_warm_cache_hit"])
        self.assertFalse(cc["post_v2_update_cache_hit"])
        self.assertEqual(cc["post_v2_update_citation"], ["QLD-BYLAW-PETS@v2"])

    def test_cli_query_json_output(self) -> None:
        env = {"PYTHONPATH": str(ROOT / "src")}
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "strata_proto.cli",
                "query",
                "What is the body corporate committee spending limit for non-emergency maintenance without a general meeting?",
                "--snapshot",
                "v2",
                "--json",
            ],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["action"], "answer")
        self.assertEqual(
            [c["versioned_id"] for c in payload["citations"]],
            ["QLD-POLICY-SPEND@v2"],
        )

    def test_cli_review_workflow(self) -> None:
        env = {"PYTHONPATH": str(ROOT / "src")}
        with tempfile.TemporaryDirectory() as tmpdir:
            q_file = Path(tmpdir) / "queue.json"
            p1 = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "strata_proto.cli",
                    "query",
                    "Can I install rooftop solar panels on the common property roof with committee-only approval?",
                    "--hitl-queue",
                    str(q_file),
                    "--json",
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            res = json.loads(p1.stdout)
            review_id = res["review_id"]
            self.assertIsNotNone(review_id)

            p2 = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "strata_proto.cli",
                    "review",
                    "--hitl-queue",
                    str(q_file),
                    "--review-id",
                    review_id,
                    "--decision",
                    "rejected",
                    "--reviewer",
                    "Synthetic Reviewer",
                    "--note",
                    "Requires AGM special resolution.",
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            reviewed = json.loads(p2.stdout)
            self.assertEqual(reviewed["status"], "rejected")


if __name__ == "__main__":
    unittest.main()
