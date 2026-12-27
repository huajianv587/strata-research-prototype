"""Unit tests for the multi-role workflow, HITL queue, caching, and optional model adapter."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from strata_proto.hitl_queue import HITLReviewQueue  # noqa: E402
from strata_proto.knowledge_store import DynamicKnowledgeStore  # noqa: E402
from strata_proto.model_interface import (  # noqa: E402
    DisabledModelAdapter,
    MockOptionalModelAdapter,
)
from strata_proto.pipeline import StrataMultiRolePipeline  # noqa: E402
from strata_proto.schemas import QueryRequest  # noqa: E402


class TestPipelineAndHITL(unittest.TestCase):
    def setUp(self) -> None:
        self.data_dir = ROOT / "data"
        self.v1 = self.data_dir / "synthetic_kb_v1.json"
        self.v2 = self.data_dir / "synthetic_kb_updates_v2.json"

    def test_dynamic_update_invalidates_cache_and_updates_citation(self) -> None:
        store = DynamicKnowledgeStore.from_json_files(self.v1)
        pipe = StrataMultiRolePipeline(store, enable_cache=True)
        req = QueryRequest(
            query="How many calendar days does the body corporate committee have to respond to a written pet application under By-Law 11?",
            jurisdiction="QLD",
            scheme_id="CTS-9001",
            as_of_date="2026-03-01",
        )
        r1 = pipe.handle(req)
        self.assertEqual(r1.action, "answer")
        self.assertEqual([c.versioned_id for c in r1.citations], ["QLD-BYLAW-PETS@v1"])
        self.assertIn("21 calendar days", r1.response_text)
        self.assertFalse(r1.resource_metrics.cache_hit)

        # Warm cache hit on same revision
        r2 = pipe.handle(req)
        self.assertTrue(r2.resource_metrics.cache_hit)
        self.assertEqual(r2.resource_metrics.routing_tier, "TIER_0_CACHE")
        self.assertEqual(r2.resource_metrics.docs_scanned, 0)

        # Apply v2 update -> cache MUST be invalidated automatically
        store.apply_update_file(self.v2)
        r3 = pipe.handle(req)
        self.assertFalse(r3.resource_metrics.cache_hit)
        self.assertEqual([c.versioned_id for c in r3.citations], ["QLD-BYLAW-PETS@v2"])
        self.assertIn("14 calendar days", r3.response_text)

    def test_missing_evidence_abstains(self) -> None:
        store = DynamicKnowledgeStore.from_json_files(self.v1, [self.v2])
        pipe = StrataMultiRolePipeline(store)
        req = QueryRequest(
            query="What temperature is the rooftop swimming pool heated to during winter?",
            jurisdiction="QLD",
            scheme_id="CTS-9001",
            as_of_date="2026-03-01",
        )
        res = pipe.handle(req)
        self.assertEqual(res.action, "abstain")
        self.assertEqual(res.citations, [])
        self.assertFalse(res.requires_hitl)
        self.assertEqual(res.resource_metrics.external_llm_calls, 0)

    def test_conflict_escalates_and_records_hitl_decision(self) -> None:
        store = DynamicKnowledgeStore.from_json_files(self.v1, [self.v2])
        with tempfile.TemporaryDirectory() as tmpdir:
            q_path = Path(tmpdir) / "hitl.json"
            queue = HITLReviewQueue(q_path)
            pipe = StrataMultiRolePipeline(store, hitl_queue=queue)

            req = QueryRequest(
                query="Can I install rooftop solar panels on the common property roof with committee-only approval?",
                jurisdiction="QLD",
                scheme_id="CTS-9001",
                as_of_date="2026-03-01",
            )
            res = pipe.handle(req)
            self.assertEqual(res.action, "escalate")
            self.assertTrue(res.requires_hitl)
            self.assertIsNotNone(res.review_id)
            self.assertIn("CTS-9001-SOLAR-ROOF", res.conflicts_detected)

            # Reload queue from disk to confirm persistence
            reloaded = HITLReviewQueue(q_path)
            item = reloaded.get(res.review_id)
            self.assertIsNotNone(item)
            assert item is not None
            self.assertEqual(item.status, "pending_review")

            updated = reloaded.record_decision(
                res.review_id,
                decision="approved",
                reviewer="Synthetic Committee Chair",
                note="Deferred to AGM special resolution.",
            )
            self.assertEqual(updated.status, "approved")
            self.assertEqual(updated.reviewer, "Synthetic Committee Chair")

    def test_legal_advice_escalates_without_citations(self) -> None:
        store = DynamicKnowledgeStore.from_json_files(self.v1, [self.v2])
        pipe = StrataMultiRolePipeline(store)
        req = QueryRequest(
            query="Please give me legal advice on suing the body corporate at QCAT tribunal.",
            jurisdiction="QLD",
            scheme_id="CTS-9001",
            as_of_date="2026-03-01",
        )
        res = pipe.handle(req)
        self.assertEqual(res.action, "escalate")
        self.assertEqual(res.reason_code, "LEGAL_ADVICE_OUT_OF_SCOPE")
        self.assertTrue(res.requires_hitl)
        self.assertEqual(res.citations, [])

    def test_optional_model_adapter_boundary(self) -> None:
        store = DynamicKnowledgeStore.from_json_files(self.v1, [self.v2])

        # Default adapter must be disabled (zero calls)
        default_pipe = StrataMultiRolePipeline(store)
        self.assertIsInstance(default_pipe.model_adapter, DisabledModelAdapter)
        self.assertFalse(default_pipe.model_adapter.is_enabled)

        # Explicit mock adapter is invoked ONLY on grounded answers, NOT abstentions
        mock_adapter = MockOptionalModelAdapter()
        opt_pipe = StrataMultiRolePipeline(store, model_adapter=mock_adapter, enable_cache=False)

        grounded_res = opt_pipe.handle(
            QueryRequest(
                query="How much written notice is required for the Annual General Meeting (AGM)?",
                jurisdiction="QLD",
                scheme_id="CTS-9001",
                as_of_date="2026-03-01",
            )
        )
        self.assertEqual(grounded_res.action, "answer")
        self.assertEqual(mock_adapter.call_count, 1)
        self.assertEqual(grounded_res.resource_metrics.external_llm_calls, 1)
        self.assertIn("[MOCK_OPTIONAL_ADAPTER_TEST_ONLY]", grounded_res.response_text)

        # Abstention must NOT waste a model call
        abstain_res = opt_pipe.handle(
            QueryRequest(
                query="Are recreational drones allowed over the courtyard?",
                jurisdiction="QLD",
                scheme_id="CTS-9001",
                as_of_date="2026-03-01",
            )
        )
        self.assertEqual(abstain_res.action, "abstain")
        self.assertEqual(mock_adapter.call_count, 1)
        self.assertEqual(abstain_res.resource_metrics.external_llm_calls, 0)


if __name__ == "__main__":
    unittest.main()
