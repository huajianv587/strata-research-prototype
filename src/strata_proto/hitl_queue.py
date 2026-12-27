"""Persistent, auditable Human-in-the-Loop (HITL) review queue."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .schemas import ReviewItem


class HITLReviewQueue:
    """Stores pending and completed human review items in a local JSON file."""

    def __init__(self, storage_path: str | Path | None = None) -> None:
        self.storage_path = Path(storage_path) if storage_path else None
        self._items: dict[str, ReviewItem] = {}
        if self.storage_path and self.storage_path.exists():
            self._load()

    def _load(self) -> None:
        assert self.storage_path is not None
        raw = json.loads(self.storage_path.read_text(encoding="utf-8"))
        for entry in raw.get("items", []):
            item = ReviewItem(**entry)
            self._items[item.review_id] = item

    def _save(self) -> None:
        if not self.storage_path:
            return
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "synthetic_data_notice": "SYNTHETIC_DATA_ONLY: Local HITL audit queue for prototype demonstration.",
            "items": [item.to_dict() for item in self._items.values()],
        }
        self.storage_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def enqueue(
        self,
        *,
        request_id: str,
        jurisdiction: str,
        scheme_id: str,
        query: str,
        assigned_queue: str,
        priority: str,
        escalation_reason: str,
        draft_summary: str,
        citations: list[dict[str, Any]],
    ) -> ReviewItem:
        review_id = f"HITL-{uuid.uuid4().hex[:8].upper()}"
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        item = ReviewItem(
            review_id=review_id,
            created_at=now_iso,
            request_id=request_id,
            jurisdiction=jurisdiction,
            scheme_id=scheme_id,
            query=query,
            assigned_queue=assigned_queue,
            priority=priority,
            escalation_reason=escalation_reason,
            draft_summary=draft_summary,
            citations=citations,
            status="pending_review",
        )
        self._items[review_id] = item
        self._save()
        return item

    def list_items(self, status: str | None = None) -> list[ReviewItem]:
        items = list(self._items.values())
        if status:
            items = [i for i in items if i.status == status]
        return items

    def get(self, review_id: str) -> ReviewItem | None:
        return self._items.get(review_id)

    def record_decision(
        self,
        review_id: str,
        *,
        decision: str,
        reviewer: str,
        note: str,
    ) -> ReviewItem:
        valid = {"approved", "rejected", "escalated_external"}
        if decision not in valid:
            raise ValueError(f"Decision must be one of {sorted(valid)}, got '{decision}'.")
        item = self._items.get(review_id)
        if item is None:
            raise KeyError(f"Review item '{review_id}' not found.")
        item.status = decision
        item.reviewer = reviewer
        item.review_note = note
        item.reviewed_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self._save()
        return item
