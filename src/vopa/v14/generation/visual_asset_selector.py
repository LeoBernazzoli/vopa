"""Pure selector for source-backed beat visual assets."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from vopa.v14.generation.beat_identity import resolve_effective_beat_entity_ids
from vopa.v14.models.enums import BeatType
from vopa.v14.models.runtime import CourseModule, VisualAssetRef

_ELIGIBLE_BEAT_TYPES = {
    BeatType.HOOK,
    BeatType.TEACH,
    BeatType.EXAMPLE,
    BeatType.RECAP,
    BeatType.BRIDGE,
}
_WHITESPACE_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class VisualAssetCandidate:
    document_image_asset_id: str
    image_id: str | None = None
    source_document_id: str | None = None
    page: int | None = None
    caption: str | None = None
    alt_text: str | None = None
    analysis_confidence: float | None = None
    source_heading: str | None = None
    decorative_candidate: bool = False
    candidate_entity_ids: list[str] = field(default_factory=list)


def apply_auto_visual_assets(
    module: CourseModule,
    candidates: list[VisualAssetCandidate],
) -> dict[str, VisualAssetRef]:
    """Attach at most one auto-selected image per eligible beat."""

    attached: dict[str, VisualAssetRef] = {}
    for beat in module.skeleton.beats if module.skeleton else []:
        if beat.type not in _ELIGIBLE_BEAT_TYPES:
            continue
        if beat.visual_asset_state != "auto_eligible":
            continue
        if beat.visual_assets:
            continue
        candidate = select_candidate_for_beat(module, beat.id, candidates)
        if candidate is None:
            continue
        ref = VisualAssetRef(
            document_image_asset_id=candidate.document_image_asset_id,
            image_id=candidate.image_id,
            asset_type="source_document",
            source_document_id=candidate.source_document_id,
            page=candidate.page,
            caption=candidate.caption,
            alt_text=candidate.alt_text,
            selection_mode="auto",
            analysis_confidence=candidate.analysis_confidence,
            source_heading=candidate.source_heading,
        )
        beat.visual_assets = [ref]
        attached[beat.id] = ref
    return attached


def select_candidate_for_beat(
    module: CourseModule,
    beat_id: str,
    candidates: list[VisualAssetCandidate],
) -> VisualAssetCandidate | None:
    ranked = rank_candidates_for_beat(module, beat_id, candidates)
    return ranked[0] if ranked else None


def rank_candidates_for_beat(
    module: CourseModule,
    beat_id: str,
    candidates: list[VisualAssetCandidate],
) -> list[VisualAssetCandidate]:
    beat = next(
        (
            candidate
            for candidate in (module.skeleton.beats if module.skeleton else [])
            if candidate.id == beat_id
        ),
        None,
    )
    if beat is None or beat.type not in _ELIGIBLE_BEAT_TYPES:
        return []

    effective_entity_ids = set(resolve_effective_beat_entity_ids(module, beat))
    if not effective_entity_ids:
        return []

    ranked: list[tuple[int, float, int, int, VisualAssetCandidate]] = []
    normalized_topic = _normalize_text(beat.topic)
    for index, candidate in enumerate(candidates):
        if candidate.decorative_candidate:
            continue
        candidate_entity_ids = {
            str(item).strip()
            for item in (candidate.candidate_entity_ids or [])
            if str(item).strip()
        }
        overlap = len(effective_entity_ids & candidate_entity_ids)
        if overlap <= 0:
            continue
        confidence = float(candidate.analysis_confidence or 0.0)
        heading_bonus = (
            0
            if normalized_topic and normalized_topic in _normalize_text(candidate.source_heading)
            else 1
        )
        page_rank = int(candidate.page or 10**6)
        ranked.append((-overlap, -confidence, heading_bonus, page_rank, candidate))

    if not ranked:
        return []
    ranked.sort(key=lambda item: item[:4])
    return [item[4] for item in ranked]


def _normalize_text(value: str | None) -> str:
    return _WHITESPACE_RE.sub(" ", str(value or "").strip().lower())
