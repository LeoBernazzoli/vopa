"""Stable beat identity helpers for canonical package operations."""

from __future__ import annotations

import hashlib
import re

from vopa.v14.models.enums import BeatType
from vopa.v14.models.runtime import Beat, CourseModule


_WHITESPACE_RE = re.compile(r"\s+")


def resolve_effective_beat_entity_ids(module: CourseModule, beat: Beat) -> list[str]:
    """Resolve canonical entity ids for a beat.

    Fallback order is intentionally stable:
    1. beat.entity_ids
    2. content_points[*].entity_ids
    3. linked teach beat entity ids for CHECK beats
    4. module objective entity ids
    """

    explicit = [str(item).strip() for item in (beat.entity_ids or []) if str(item).strip()]
    if explicit:
        return _dedupe(explicit)

    from_points: list[str] = []
    for point in beat.content_points or []:
        from_points.extend(
            str(item).strip()
            for item in (point.entity_ids or [])
            if str(item).strip()
        )
    if from_points:
        return _dedupe(from_points)

    if beat.type == BeatType.CHECK and beat.linked_teach_beat_id:
        linked_id = str(beat.linked_teach_beat_id).strip()
        for candidate in module.skeleton.beats if module.skeleton else []:
            if candidate.id == linked_id:
                linked_entities = [
                    str(item).strip()
                    for item in (candidate.entity_ids or [])
                    if str(item).strip()
                ]
                if linked_entities:
                    return _dedupe(linked_entities)
                break

    from_objectives: list[str] = []
    for objective in module.objectives or []:
        from_objectives.extend(
            str(item).strip()
            for item in (objective.entity_ids or [])
            if str(item).strip()
        )
    return _dedupe(from_objectives)


def stable_beat_id(module_id: str, beat: Beat, module: CourseModule) -> str:
    """Build a deterministic beat id from semantic identity, not position."""

    effective_entity_ids = sorted(resolve_effective_beat_entity_ids(module, beat))
    anchor = _normalize_text(_beat_anchor(beat))
    content_signature = _normalize_text(_beat_content_signature(beat))
    payload = "|".join(
        [
            str(module_id or "").strip(),
            str(beat.type.value if hasattr(beat.type, "value") else beat.type or "").strip(),
            anchor,
            ",".join(effective_entity_ids),
            content_signature,
        ]
    )
    digest = hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]
    return f"beat_{digest}"


def assign_stable_beat_ids(module: CourseModule) -> dict[str, str]:
    """Assign stable ids to all module beats and keep CHECK links coherent."""

    old_to_new: dict[str, str] = {}
    beats = list(module.skeleton.beats or []) if module.skeleton else []
    computed_entity_ids: dict[str, list[str]] = {}
    computed_ids: dict[str, str] = {}
    for beat in beats:
        effective_entity_ids = resolve_effective_beat_entity_ids(module, beat)
        computed_entity_ids[str(beat.id)] = list(effective_entity_ids)
        if effective_entity_ids and not beat.entity_ids:
            beat.entity_ids = list(effective_entity_ids)
        computed_ids[str(beat.id)] = stable_beat_id(module.id, beat, module)

    for beat in beats:
        old_id = str(beat.id)
        effective_entity_ids = computed_entity_ids.get(old_id) or []
        if effective_entity_ids and not beat.entity_ids:
            beat.entity_ids = list(effective_entity_ids)
        new_id = computed_ids[old_id]
        beat.id = new_id
        old_to_new[old_id] = new_id

    for beat in beats:
        if beat.type == BeatType.CHECK and beat.linked_teach_beat_id:
            beat.linked_teach_beat_id = old_to_new.get(
                str(beat.linked_teach_beat_id),
                beat.linked_teach_beat_id,
            )
    return old_to_new


def _beat_anchor(beat: Beat) -> str:
    if beat.type == BeatType.CHECK:
        return " ".join(
            part for part in [beat.topic or "", beat.question or ""] if part
        )
    if beat.type == BeatType.PRACTICE:
        return " ".join(
            part for part in [beat.topic or "", beat.scenario or "", beat.task or ""] if part
        )
    points = " ".join(point.point for point in (beat.content_points or []) if point.point)
    return " ".join(part for part in [beat.topic or "", points] if part)


def _beat_content_signature(beat: Beat) -> str:
    if beat.type == BeatType.CHECK:
        return " ".join(
            part
            for part in [beat.question or "", beat.expected_answer or ""]
            if part
        )
    if beat.type == BeatType.PRACTICE:
        return " ".join(
            part
            for part in [beat.scenario or "", beat.task or "", beat.success_criteria or ""]
            if part
        )
    return " ".join(point.point for point in (beat.content_points or []) if point.point)


def _normalize_text(value: str) -> str:
    return _WHITESPACE_RE.sub(" ", str(value or "").strip().lower())


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result
