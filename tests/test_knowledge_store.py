"""Unit tests for DynamicKnowledgeStore versioning, scoping, and conflict detection."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from strata_proto.knowledge_store import DynamicKnowledgeStore  # noqa: E402


class TestDynamicKnowledgeStore(unittest.TestCase):
    def setUp(self) -> None:
        self.data_dir = ROOT / "data"
        self.v1 = self.data_dir / "synthetic_kb_v1.json"
        self.v2 = self.data_dir / "synthetic_kb_updates_v2.json"

    def test_v1_load_and_active_scope(self) -> None:
        store = DynamicKnowledgeStore.from_json_files(self.v1)
        self.assertEqual(store.snapshot_version, "v1")
        qld_docs = store.active_documents(
            as_of_date="2025-07-01", jurisdiction="QLD", scheme_id="CTS-9001"
        )
        nsw_docs = store.active_documents(
            as_of_date="2025-07-01", jurisdiction="NSW", scheme_id="SP-4040"
        )
        self.assertEqual(len(qld_docs), 9)
        self.assertEqual(len(nsw_docs), 1)
        self.assertEqual(nsw_docs[0].versioned_id, "NSW-SOP-BYLAW-REVIEW@v1")

    def test_v2_supersession_respects_as_of_date(self) -> None:
        store = DynamicKnowledgeStore.from_json_files(self.v1, [self.v2])
        # Before v2 effective dates (2025-07-01), v1 should still be active
        active_2025 = {
            d.versioned_id
            for d in store.active_documents(
                as_of_date="2025-07-01", jurisdiction="QLD", scheme_id="CTS-9001"
            )
        }
        self.assertIn("QLD-BYLAW-PETS@v1", active_2025)
        self.assertNotIn("QLD-BYLAW-PETS@v2", active_2025)

        # After v2 effective dates (2026-03-01), v2 supersedes v1
        active_2026 = {
            d.versioned_id
            for d in store.active_documents(
                as_of_date="2026-03-01", jurisdiction="QLD", scheme_id="CTS-9001"
            )
        }
        self.assertIn("QLD-BYLAW-PETS@v2", active_2026)
        self.assertNotIn("QLD-BYLAW-PETS@v1", active_2026)
        self.assertIn("QLD-BYLAW-EV-CHARGING@v2", active_2026)
        self.assertNotIn("QLD-BYLAW-EV-CHARGING@v1", active_2026)

    def test_conflict_group_detection(self) -> None:
        store = DynamicKnowledgeStore.from_json_files(self.v1, [self.v2])
        conflicts = store.detect_conflict_groups(as_of_date="2026-03-01")
        self.assertIn("CTS-9001-SOLAR-ROOF", conflicts)
        self.assertEqual(
            conflicts["CTS-9001-SOLAR-ROOF"],
            ("QLD-MEMO-SOLAR-A@v1", "QLD-MEMO-SOLAR-B@v1"),
        )

        out = store.retrieve(
            "Can I install rooftop solar panels on common property roof?",
            as_of_date="2026-03-01",
            jurisdiction="QLD",
            scheme_id="CTS-9001",
        )
        self.assertIn("CTS-9001-SOLAR-ROOF", out.conflicts_detected)
        cited = {c.versioned_id for c in out.citations}
        self.assertIn("QLD-MEMO-SOLAR-A@v1", cited)
        self.assertIn("QLD-MEMO-SOLAR-B@v1", cited)

    def test_cross_jurisdiction_isolation(self) -> None:
        store = DynamicKnowledgeStore.from_json_files(self.v1, [self.v2])
        out = store.retrieve(
            "short-term Airbnb rental letting principal place of residence",
            as_of_date="2026-03-01",
            jurisdiction="QLD",
            scheme_id="CTS-9001",
        )
        for cite in out.citations:
            self.assertEqual(cite.jurisdiction, "QLD")
            self.assertEqual(cite.scheme_id, "CTS-9001")


if __name__ == "__main__":
    unittest.main()
