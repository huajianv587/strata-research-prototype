"""Dynamic, version-aware synthetic knowledge store with pure-stdlib BM25 retrieval.

Supports:
- Loading a base snapshot (e.g., v1) and applying incremental update batches (e.g., v2).
- Tracking supersession chains (`QLD-BYLAW-PETS@v2` supersedes `QLD-BYLAW-PETS@v1`).
- Filtering strictly by effective date, jurisdiction, and strata scheme ID.
- Detecting active conflicting documents sharing a `conflict_group`.
- Transparent lexical retrieval (BM25) with zero third-party dependencies.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .schemas import Citation, KnowledgeDoc

STOPWORDS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "before",
        "by",
        "can",
        "does",
        "do",
        "for",
        "from",
        "has",
        "have",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "many",
        "may",
        "much",
        "must",
        "my",
        "not",
        "of",
        "on",
        "or",
        "our",
        "per",
        "please",
        "should",
        "that",
        "the",
        "their",
        "this",
        "to",
        "under",
        "was",
        "we",
        "what",
        "when",
        "where",
        "whether",
        "who",
        "will",
        "with",
        "without",
        "would",
    }
)

# Very broad domain words that appear across almost every strata document and
# should not by themselves count as strong topical evidence.
GENERIC_DOMAIN_TERMS: frozenset[str] = frozenset(
    {
        "aud",
        "body",
        "bylaw",
        "by",
        "corporate",
        "cts",
        "cts-9001",
        "law",
        "lot",
        "nsw",
        "owner",
        "owners",
        "policy",
        "property",
        "qld",
        "rule",
        "rules",
        "scheme",
        "strata",
        "synthetic",
        "unit",
    }
)


def tokenize(text: str) -> list[str]:
    """Deterministic lowercase alphanumeric tokenizer with stopword removal."""
    raw_tokens = re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)?", text.lower())
    tokens: list[str] = []
    for tok in raw_tokens:
        if len(tok) <= 1 or tok in STOPWORDS:
            continue
        # Basic plural stripping (lightweight, deterministic, no external NLP libs)
        if len(tok) > 4 and tok.endswith("ies"):
            norm = tok[:-3] + "y"
        elif len(tok) > 4 and tok.endswith("s") and not tok.endswith("ss"):
            norm = tok[:-1]
        else:
            norm = tok
        tokens.append(norm)
    return tokens


@dataclass(frozen=True)
class UpdateSummary:
    """Audit summary returned when a dynamic knowledge update batch is applied."""

    snapshot_version: str
    snapshot_date: str
    added_docs: tuple[str, ...]
    superseded_docs: tuple[str, ...]
    active_conflict_groups: dict[str, tuple[str, ...]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "snapshot_version": self.snapshot_version,
            "snapshot_date": self.snapshot_date,
            "added_docs": list(self.added_docs),
            "superseded_docs": list(self.superseded_docs),
            "active_conflict_groups": {
                k: list(v) for k, v in self.active_conflict_groups.items()
            },
        }


@dataclass(frozen=True)
class RetrievalOutput:
    """Result of querying the knowledge store."""

    citations: tuple[Citation, ...]
    docs_scanned: int
    scope_doc_count: int
    top_score: float
    top_specific_overlap: int
    top_query_coverage: float
    conflicts_detected: tuple[str, ...]
    superseded_notes: tuple[str, ...]


class DynamicKnowledgeStore:
    """Versioned in-memory knowledge store supporting incremental updates."""

    def __init__(self) -> None:
        self._docs_by_vid: dict[str, KnowledgeDoc] = {}
        self._superseded_by: dict[str, str] = {}
        self._doc_tokens: dict[str, Counter[str]] = {}
        self._doc_lengths: dict[str, int] = {}
        self.snapshot_version: str = "empty"
        self.snapshot_date: str = ""
        self.revision: int = 0
        self.update_history: list[UpdateSummary] = []

    @classmethod
    def from_json_files(
        cls, base_path: str | Path, update_paths: list[str | Path] | None = None
    ) -> "DynamicKnowledgeStore":
        store = cls()
        store.load_snapshot(base_path)
        for upd in update_paths or []:
            store.apply_update_file(upd)
        return store

    def _index_doc(self, doc: KnowledgeDoc) -> None:
        self._docs_by_vid[doc.versioned_id] = doc
        combined_text = " ".join(
            [doc.title, " ".join(doc.keywords), doc.content]
        )
        toks = tokenize(combined_text)
        self._doc_tokens[doc.versioned_id] = Counter(toks)
        self._doc_lengths[doc.versioned_id] = max(len(toks), 1)
        if doc.supersedes:
            self._superseded_by[doc.supersedes] = doc.versioned_id

    @staticmethod
    def _parse_doc(raw: dict[str, Any]) -> KnowledgeDoc:
        return KnowledgeDoc(
            doc_id=raw["doc_id"],
            version=int(raw["version"]),
            title=raw["title"],
            jurisdiction=raw["jurisdiction"].upper(),
            scheme_id=raw["scheme_id"].upper(),
            category=raw["category"],
            effective_date=raw["effective_date"],
            status=raw.get("status", "active"),
            content=raw["content"],
            source_ref=raw["source_ref"],
            risk_level=raw.get("risk_level", "low"),
            supersedes=raw.get("supersedes"),
            conflict_group=raw.get("conflict_group"),
            keywords=tuple(raw.get("keywords", ())),
        )

    def load_snapshot(self, path: str | Path) -> UpdateSummary:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        meta = payload.get("dataset_metadata", {})
        added: list[str] = []
        superseded: list[str] = []
        for raw in payload.get("documents", []):
            doc = self._parse_doc(raw)
            self._index_doc(doc)
            added.append(doc.versioned_id)
            if doc.supersedes:
                superseded.append(doc.supersedes)
        self.snapshot_version = meta.get("snapshot_version", "v1")
        self.snapshot_date = meta.get("snapshot_date", "")
        self.revision += 1
        summary = UpdateSummary(
            snapshot_version=self.snapshot_version,
            snapshot_date=self.snapshot_date,
            added_docs=tuple(added),
            superseded_docs=tuple(superseded),
            active_conflict_groups=self.detect_conflict_groups(),
        )
        self.update_history.append(summary)
        return summary

    def apply_update_file(self, path: str | Path) -> UpdateSummary:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        meta = payload.get("dataset_metadata", {})
        added: list[str] = []
        superseded: list[str] = []
        for raw in payload.get("updates", []):
            doc = self._parse_doc(raw)
            self._index_doc(doc)
            added.append(doc.versioned_id)
            if doc.supersedes:
                superseded.append(doc.supersedes)
        self.snapshot_version = meta.get("snapshot_version", f"rev-{self.revision + 1}")
        self.snapshot_date = meta.get("snapshot_date", self.snapshot_date)
        self.revision += 1
        summary = UpdateSummary(
            snapshot_version=self.snapshot_version,
            snapshot_date=self.snapshot_date,
            added_docs=tuple(added),
            superseded_docs=tuple(superseded),
            active_conflict_groups=self.detect_conflict_groups(),
        )
        self.update_history.append(summary)
        return summary

    def all_documents(self) -> list[KnowledgeDoc]:
        return list(self._docs_by_vid.values())

    def active_documents(
        self,
        as_of_date: str | None = None,
        jurisdiction: str | None = None,
        scheme_id: str | None = None,
    ) -> list[KnowledgeDoc]:
        """Return currently effective, non-superseded documents for a scope."""
        active: list[KnowledgeDoc] = []
        jur = jurisdiction.upper() if jurisdiction else None
        sch = scheme_id.upper() if scheme_id else None

        for vid, doc in self._docs_by_vid.items():
            if doc.status != "active":
                continue
            if as_of_date and doc.effective_date > as_of_date:
                continue
            # Check if superseded by another document that is already effective
            successor_vid = self._superseded_by.get(vid)
            if successor_vid and successor_vid in self._docs_by_vid:
                successor = self._docs_by_vid[successor_vid]
                if not as_of_date or successor.effective_date <= as_of_date:
                    continue
            if jur and doc.jurisdiction != jur:
                continue
            if sch and doc.scheme_id != sch:
                continue
            active.append(doc)
        return active

    def detect_conflict_groups(
        self, as_of_date: str | None = None
    ) -> dict[str, tuple[str, ...]]:
        """Identify active document groups explicitly flagged with conflicting clauses."""
        groups: dict[str, list[str]] = {}
        for doc in self.active_documents(as_of_date=as_of_date):
            if doc.conflict_group:
                groups.setdefault(doc.conflict_group, []).append(doc.versioned_id)
        return {
            grp: tuple(sorted(vids))
            for grp, vids in groups.items()
            if len(vids) > 1
        }

    def retrieve(
        self,
        query: str,
        *,
        as_of_date: str | None = None,
        jurisdiction: str | None = None,
        scheme_id: str | None = None,
        top_k: int = 3,
        enforce_scope: bool = True,
        use_version_resolution: bool = True,
    ) -> RetrievalOutput:
        """BM25 lexical retrieval over scoped active (or unfiltered) documents."""
        if use_version_resolution:
            candidates = self.active_documents(
                as_of_date=as_of_date,
                jurisdiction=jurisdiction if enforce_scope else None,
                scheme_id=scheme_id if enforce_scope else None,
            )
        else:
            candidates = [
                d
                for d in self._docs_by_vid.values()
                if (not enforce_scope or (
                    (not jurisdiction or d.jurisdiction == jurisdiction.upper())
                    and (not scheme_id or d.scheme_id == scheme_id.upper())
                ))
            ]

        scope_count = len(candidates)
        if not candidates:
            return RetrievalOutput(
                citations=(),
                docs_scanned=0,
                scope_doc_count=0,
                top_score=0.0,
                top_specific_overlap=0,
                top_query_coverage=0.0,
                conflicts_detected=(),
                superseded_notes=(),
            )

        q_tokens = tokenize(query)
        unique_q = list(dict.fromkeys(q_tokens))
        specific_q = [t for t in unique_q if t not in GENERIC_DOMAIN_TERMS]

        n_docs = len(candidates)
        avg_dl = (
            sum(self._doc_lengths[d.versioned_id] for d in candidates) / n_docs
        )

        # Document frequency across candidate corpus
        df: Counter[str] = Counter()
        for doc in candidates:
            counts = self._doc_tokens[doc.versioned_id]
            for term in unique_q:
                if counts.get(term, 0) > 0:
                    df[term] += 1

        k1 = 1.5
        b = 0.75
        scored: list[tuple[float, int, float, tuple[str, ...], KnowledgeDoc]] = []

        for doc in candidates:
            counts = self._doc_tokens[doc.versioned_id]
            dl = self._doc_lengths[doc.versioned_id]
            score = 0.0
            matched: list[str] = []
            specific_matched: list[str] = []

            for term in unique_q:
                tf = counts.get(term, 0)
                if tf <= 0:
                    continue
                matched.append(term)
                if term not in GENERIC_DOMAIN_TERMS:
                    specific_matched.append(term)
                idf = math.log(1.0 + (n_docs - df[term] + 0.5) / (df[term] + 0.5))
                denom = tf + k1 * (1.0 - b + b * (dl / max(avg_dl, 1.0)))
                term_weight = 0.35 if term in GENERIC_DOMAIN_TERMS else 1.0
                score += term_weight * idf * ((tf * (k1 + 1.0)) / denom)

            # Small deterministic boost for explicit keyword hits
            kw_tokens = set(tokenize(" ".join(doc.keywords)))
            kw_specific_hits = sum(
                1 for t in specific_matched if t in kw_tokens
            )
            score += 0.35 * kw_specific_hits

            coverage = (
                len(specific_matched) / max(len(specific_q), 1)
                if specific_q
                else (len(matched) / max(len(unique_q), 1))
            )
            scored.append(
                (score, len(specific_matched), coverage, tuple(matched), doc)
            )

        scored.sort(key=lambda item: (item[0], item[1], item[4].version), reverse=True)

        # Keep positive-scoring candidates up to top_k
        selected = [item for item in scored if item[0] > 0.0][:top_k]

        # If a selected document belongs to an active conflict group, make sure
        # all conflicting peers in the active scope are surfaced for safety!
        selected_vids = {item[4].versioned_id for item in selected}
        active_by_group: dict[str, list[KnowledgeDoc]] = {}
        for doc in candidates:
            if doc.conflict_group:
                active_by_group.setdefault(doc.conflict_group, []).append(doc)

        conflicts_detected: list[str] = []
        extra_conflict_entries: list[
            tuple[float, int, float, tuple[str, ...], KnowledgeDoc]
        ] = []
        best_score = selected[0][0] if selected else 0.0
        for score, spec_cnt, cov, matched, doc in selected:
            is_topically_relevant = (
                spec_cnt >= 2
                and best_score > 0.0
                and score >= best_score * 0.45
            )
            if (
                is_topically_relevant
                and doc.conflict_group
                and len(active_by_group.get(doc.conflict_group, [])) > 1
            ):
                if doc.conflict_group not in conflicts_detected:
                    conflicts_detected.append(doc.conflict_group)
                for peer in active_by_group[doc.conflict_group]:
                    if peer.versioned_id not in selected_vids:
                        selected_vids.add(peer.versioned_id)
                        extra_conflict_entries.append(
                            (score * 0.95, spec_cnt, cov, matched, peer)
                        )
        selected.extend(extra_conflict_entries)

        citations: list[Citation] = []
        superseded_notes: list[str] = []
        for score, _spec_cnt, _cov, matched, doc in selected:
            citations.append(
                Citation(
                    versioned_id=doc.versioned_id,
                    doc_id=doc.doc_id,
                    version=doc.version,
                    title=doc.title,
                    effective_date=doc.effective_date,
                    jurisdiction=doc.jurisdiction,
                    scheme_id=doc.scheme_id,
                    source_ref=doc.source_ref,
                    score=round(score, 4),
                    matched_terms=matched,
                    snippet=doc.content,
                    supersedes=doc.supersedes,
                    conflict_group=doc.conflict_group,
                )
            )
            if doc.supersedes:
                superseded_notes.append(
                    f"{doc.versioned_id} supersedes {doc.supersedes} (effective {doc.effective_date})"
                )

        top_score = selected[0][0] if selected else 0.0
        top_spec = selected[0][1] if selected else 0
        top_cov = selected[0][2] if selected else 0.0

        return RetrievalOutput(
            citations=tuple(citations),
            docs_scanned=scope_count,
            scope_doc_count=scope_count,
            top_score=round(top_score, 4),
            top_specific_overlap=top_spec,
            top_query_coverage=round(top_cov, 4),
            conflicts_detected=tuple(conflicts_detected),
            superseded_notes=tuple(superseded_notes),
        )
