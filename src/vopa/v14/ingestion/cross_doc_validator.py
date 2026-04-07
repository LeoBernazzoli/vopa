"""Cross-document validation utilities for multi-document ingestion."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase


@dataclass
class CrossDocReport:
    """Quality report for a multi-document CKB."""

    entity_conflicts: list[dict] = field(default_factory=list)
    coverage_balance: dict[str, float] = field(default_factory=dict)
    dominant_doc_warning: bool = False
    orphan_entities: list[str] = field(default_factory=list)
    quality_score: float = 1.0

    def to_dict(self) -> dict:
        return asdict(self)


class CrossDocValidator:
    """Runs non-blocking validation checks on cross-document CKB quality."""

    def __init__(self, ckb: CompanyKnowledgeBase) -> None:
        self.ckb = ckb

    def validate(self) -> CrossDocReport:
        conflicts = self._detect_conflicts()
        coverage = self._coverage_balance()
        dominant = any(ratio > 0.8 for ratio in coverage.values()) if coverage else False
        orphans = self._find_orphans()

        quality = self._compute_quality_score(
            conflict_count=len(conflicts),
            dominant=dominant,
            orphan_count=len(orphans),
            total_entities=max(len(self.ckb.entities), 1),
        )

        return CrossDocReport(
            entity_conflicts=conflicts,
            coverage_balance=coverage,
            dominant_doc_warning=dominant,
            orphan_entities=orphans,
            quality_score=quality,
        )

    def _detect_conflicts(self) -> list[dict]:
        """Detect entities with potentially conflicting cross-document evidence."""
        conflicts: list[dict] = []

        for entity in self.ckb.entities.values():
            if len(entity.sources) < 2:
                continue

            per_doc_text: dict[str, list[str]] = {}
            for source in entity.sources:
                text = (source.raw_text or "").strip()
                if not text:
                    continue
                per_doc_text.setdefault(source.document_id, []).append(text)

            if len(per_doc_text) < 2:
                continue

            representative = {
                doc_id: max(texts, key=len)
                for doc_id, texts in per_doc_text.items()
                if texts
            }
            doc_ids = sorted(representative.keys())
            if len(doc_ids) < 2:
                continue

            base_doc = doc_ids[0]
            base_text = representative[base_doc]
            for other_doc in doc_ids[1:]:
                other_text = representative[other_doc]
                overlap = self._keyword_overlap(base_text, other_text)
                if overlap < 0.15:
                    conflicts.append(
                        {
                            "entity_id": entity.id,
                            "entity_name": entity.canonical_name,
                            "documents": [base_doc, other_doc],
                            "overlap": round(overlap, 3),
                        }
                    )
                    break

        return conflicts

    def _coverage_balance(self) -> dict[str, float]:
        """Compute percentage coverage of entities per source document."""
        per_doc_entities: dict[str, set[str]] = {}
        for entity in self.ckb.entities.values():
            for source in entity.sources:
                if source.document_id:
                    per_doc_entities.setdefault(source.document_id, set()).add(entity.id)

        if not per_doc_entities:
            return {}

        total = sum(len(ids) for ids in per_doc_entities.values())
        if total == 0:
            return {}

        return {
            doc_id: round(len(entity_ids) / total, 4)
            for doc_id, entity_ids in per_doc_entities.items()
        }

    def _find_orphans(self) -> list[str]:
        """Find entities tied to one document with no cross-doc relation links."""
        orphans: list[str] = []

        for entity in self.ckb.entities.values():
            doc_ids = {s.document_id for s in entity.sources if s.document_id}
            if len(doc_ids) != 1:
                continue

            relation_doc_ids: set[str] = set()
            for relation in self.ckb.get_relations_for_entity(entity.id):
                other_id = (
                    relation.target_entity_id
                    if relation.source_entity_id == entity.id
                    else relation.source_entity_id
                )
                other = self.ckb.get_entity(other_id)
                if not other:
                    continue
                relation_doc_ids.update(
                    s.document_id for s in other.sources if s.document_id
                )

            if not relation_doc_ids or relation_doc_ids.issubset(doc_ids):
                orphans.append(entity.id)

        return sorted(orphans)

    @staticmethod
    def _keyword_overlap(a: str, b: str) -> float:
        tokens_a = {t for t in a.lower().split() if len(t) > 3}
        tokens_b = {t for t in b.lower().split() if len(t) > 3}
        if not tokens_a or not tokens_b:
            return 0.0
        return len(tokens_a.intersection(tokens_b)) / len(tokens_a.union(tokens_b))

    @staticmethod
    def _compute_quality_score(
        conflict_count: int,
        dominant: bool,
        orphan_count: int,
        total_entities: int,
    ) -> float:
        penalty = 0.0
        penalty += min(conflict_count * 0.08, 0.4)
        if dominant:
            penalty += 0.2
        penalty += min((orphan_count / max(total_entities, 1)) * 0.4, 0.4)
        return max(0.0, round(1.0 - penalty, 3))
