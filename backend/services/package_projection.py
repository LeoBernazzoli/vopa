"""Project canonical V15 packages into backend material/module rows."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.enums import MaterialStatus
from backend.models.material import Material, MaterialModule
from backend.services.assembler import _md_to_html
from backend.services.document_converter import (
    document_json_to_html,
    document_json_to_markdown,
    html_to_document_json,
)
from backend.services.editor_projection_merge import (
    apply_notes_overlay_ops,
    apply_overlay_ops,
    apply_speaker_notes_overlay_ops,
    stabilize_document_json_ids,
)
from vopa.v14.models.enums import BeatType
from vopa.v14.models.runtime import CourseModule, CoursePackage


async def project_package_to_material_rows(
    db: AsyncSession,
    material: Material,
    package: CoursePackage,
    *,
    config_warnings: list[str] | None = None,
    generation_engine: str = "v15_generation_service",
) -> list[MaterialModule]:
    """Write the current CoursePackage into the product-facing material shell."""
    package_dict = package.to_dict()
    modules_dict = package_dict.get("modules", [])
    result = await db.execute(
        select(MaterialModule)
        .where(MaterialModule.material_id == material.id)
        .order_by(MaterialModule.order_index)
    )
    existing_modules = list(result.scalars().all())
    by_canonical = {
        module.canonical_module_id: module
        for module in existing_modules
        if module.canonical_module_id
    }
    by_order = {module.order_index: module for module in existing_modules}

    projected: list[MaterialModule] = []
    matched_ids: set = set()

    for idx, module in enumerate(package.modules):
        module_dict = modules_dict[idx] if idx < len(modules_dict) else {}
        row = by_canonical.get(module.id) or by_order.get(module.sequence_order)
        if row is None:
            row = MaterialModule(
                material_id=material.id,
                order_index=module.sequence_order,
                title=module.title,
            )
            db.add(row)

        markdown = _render_module_markdown(
            package=package,
            module=module,
            module_dict=module_dict,
            is_first=idx == 0,
            is_last=idx == len(package.modules) - 1,
        )
        html = _md_to_html(markdown)
        base_content_json = stabilize_document_json_ids(
            html_to_document_json(html),
            namespace=f"{package.id}:{module.id}",
        )
        base_notes_md = _build_module_notes(module)
        base_speaker_notes_md = _build_module_speaker_notes(module)
        overlay_ops = list(row.overlay_ops_json or [])
        resolved_content_json = apply_overlay_ops(base_content_json, overlay_ops)
        resolved_html = document_json_to_html(resolved_content_json)
        resolved_markdown = document_json_to_markdown(resolved_content_json)
        resolved_notes_md = apply_notes_overlay_ops(base_notes_md, overlay_ops)
        resolved_speaker_notes_md = apply_speaker_notes_overlay_ops(
            base_speaker_notes_md, overlay_ops
        )
        canonical_projection_version = int(
            package.generation_metadata.get("canonical_state_version") or 1
        )
        current_projection_version = int(row.projection_version or 0)
        projection_version = max(
            canonical_projection_version,
            current_projection_version + 1 if row.id is not None else canonical_projection_version,
        )

        row.order_index = module.sequence_order
        row.title = module.title
        row.canonical_module_id = module.id
        row.base_content_json = base_content_json
        row.base_notes_md = base_notes_md
        row.base_speaker_notes_md = base_speaker_notes_md
        row.content_md = resolved_markdown or markdown
        row.content_html = resolved_html
        row.content_json = resolved_content_json
        row.notes_md = resolved_notes_md
        row.speaker_notes_md = resolved_speaker_notes_md
        row.assessment = module_dict.get("assessment")
        row.source_entity_ids = _unique(
            [
                *module.retrieval_context.primary_entity_ids,
                *module.retrieval_context.context_entity_ids,
            ]
        )
        row.source_chunk_ids = _unique(
            [
                *module.retrieval_context.primary_chunk_ids,
                *module.retrieval_context.supporting_chunk_ids,
            ]
        )
        row.duration_minutes = module.estimated_duration_minutes or None
        row.bloom_level = _resolve_module_bloom_level(module_dict)
        row.projection_version = int(projection_version)
        row.is_manually_edited = bool(overlay_ops)
        projected.append(row)
        if row.id is not None:
            matched_ids.add(row.id)

    for row in existing_modules:
        if row.id in matched_ids:
            continue
        if row.is_manually_edited:
            continue
        await db.delete(row)

    material.title = package.metadata.title or material.title
    if package.course_opening.course_overview and not material.description:
        material.description = package.course_opening.course_overview
    material.module_count = len(projected)
    material.total_duration_minutes = (
        package.metadata.estimated_duration_minutes
        or sum((module.duration_minutes or 0) for module in projected)
        or None
    )
    material.status = MaterialStatus.READY.value
    material.error_message = None
    material.proposed_structure = _build_material_structure(package)
    material.generation_stats = {
        **(material.generation_stats or {}),
        "runtime": generation_engine,
        "package_id": package.id,
        "blueprint_id": package.blueprint_id,
        "canonical_state_version": package.generation_metadata.get("canonical_state_version"),
        "canonical_projection_dirty": False,
        "canonical_projection_dirty_reasons": [],
        "has_presentation_overlays": any(bool(module.overlay_ops_json) for module in projected),
        "config_warnings": config_warnings or [],
    }

    await db.flush()
    return projected


def _render_module_markdown(
    *,
    package: CoursePackage,
    module: CourseModule,
    module_dict: dict[str, Any],
    is_first: bool,
    is_last: bool,
) -> str:
    lines: list[str] = []

    if is_first:
        if package.course_opening.hook_content:
            lines.append("## Apertura del corso")
            lines.append(package.course_opening.hook_content)
            lines.append("")
        if package.course_opening.course_overview:
            lines.append("## Panoramica")
            lines.append(package.course_opening.course_overview)
            lines.append("")

    if module.transition_in:
        lines.append("## Introduzione")
        lines.append(module.transition_in)
        lines.append("")

    if module.objectives:
        lines.append("## Obiettivi")
        for objective in module.objectives:
            lines.append(f"- {objective.statement}")
        lines.append("")

    for beat in module.skeleton.beats:
        lines.extend(_render_beat(beat))

    assessment = module_dict.get("assessment") or {}
    questions = assessment.get("questions") or []
    if questions:
        lines.append("## Verifica")
        for index, question in enumerate(questions, start=1):
            lines.append(f"{index}. {question.get('question_text', '').strip()}")
        lines.append("")

    if module.transition_out:
        lines.append("## Transizione")
        lines.append(module.transition_out)
        lines.append("")

    if is_last:
        lines.extend(_render_course_closing(package))

    return "\n".join(line for line in lines if line is not None).strip() + "\n"


def _render_beat(beat) -> list[str]:
    beat_type = _normalize_beat_type(beat.type)
    topic = beat.topic or "Senza titolo"
    lines: list[str] = []

    if beat_type == BeatType.TEACH:
        lines.append(f"## {topic}")
        lines.extend(_render_content_points(beat.content_points))
        lines.append("")
        return lines

    if beat_type == BeatType.HOOK:
        lines.append(f"## Introduzione: {topic}")
        lines.extend(_render_content_points(beat.content_points))
        lines.append("")
        return lines

    if beat_type == BeatType.EXAMPLE:
        lines.append(f"## Esempio: {topic}")
        lines.extend(_render_content_points(beat.content_points))
        lines.append("")
        return lines

    if beat_type == BeatType.CHECK:
        lines.append(f"## Check: {topic}")
        if beat.question:
            lines.append(f"> {beat.question}")
        if beat.expected_answer:
            lines.append(f"*Risposta attesa:* {beat.expected_answer}")
        lines.append("")
        return lines

    if beat_type == BeatType.PRACTICE:
        lines.append(f"## Esercitazione: {topic}")
        if beat.scenario:
            lines.append(f"**Scenario**: {beat.scenario}")
        if beat.task:
            lines.append(f"**Compito**: {beat.task}")
        if beat.success_criteria:
            lines.append(f"**Criteri di successo**: {beat.success_criteria}")
        lines.append("")
        return lines

    if beat_type == BeatType.RECAP:
        lines.append(f"## Riepilogo: {topic}")
        lines.extend(_render_content_points(beat.content_points))
        lines.append("")
        return lines

    if beat_type == BeatType.BRIDGE:
        lines.append(f"## Collegamento: {topic}")
        lines.extend(_render_content_points(beat.content_points))
        lines.append("")
        return lines

    lines.append(f"## {topic}")
    lines.extend(_render_content_points(getattr(beat, "content_points", [])))
    lines.append("")
    return lines


def _render_content_points(content_points: list[Any]) -> list[str]:
    rendered: list[str] = []
    for item in content_points or []:
        point = getattr(item, "point", "") or ""
        cleaned = point.strip()
        if cleaned:
            rendered.append(f"- {cleaned}")
    if not rendered:
        rendered.append("- Contenuto in revisione")
    return rendered


def _render_course_closing(package: CoursePackage) -> list[str]:
    lines: list[str] = []
    closing = package.course_closing
    if not any(
        [closing.summary_points, closing.next_steps, closing.closing_message, package.glossary]
    ):
        return lines

    lines.append("## Chiusura del corso")
    for point in closing.summary_points:
        lines.append(f"- {point}")
    if closing.next_steps:
        lines.append(f"**Prossimi passi:** {closing.next_steps}")
    if closing.closing_message:
        lines.append(closing.closing_message)
    lines.append("")

    if package.glossary:
        lines.append("## Glossario essenziale")
        for entry in package.glossary:
            lines.append(f"- **{entry.term}**: {entry.definition}")
        lines.append("")

    return lines


def _build_module_notes(module: CourseModule) -> str | None:
    notes: list[str] = []
    if module.anticipated_misconceptions:
        notes.append("Misconceptions:")
        for item in module.anticipated_misconceptions:
            notes.append(f"- {item.description}")
    if module.fallbacks:
        notes.append("Fallbacks:")
        for item in module.fallbacks:
            notes.append(f"- {item.content_hint}")
    if not notes:
        return None
    return "\n".join(notes)


def _build_module_speaker_notes(_module: CourseModule) -> str | None:
    return None


def _build_material_structure(package: CoursePackage) -> dict[str, Any]:
    modules = []
    for module in package.modules:
        modules.append(
            {
                "order_index": module.sequence_order,
                "title": module.title,
                "estimated_duration_min": module.estimated_duration_minutes,
                "entities": list(module.retrieval_context.primary_entity_ids),
                "context_entities": list(module.retrieval_context.context_entity_ids),
                "chunk_ids": list(module.retrieval_context.primary_chunk_ids),
                "bloom_target": _resolve_module_bloom_level_from_objectives(module),
            }
        )

    return {
        "modules": modules,
        "warnings": [],
        "source": "v15_package_projection",
    }


def _resolve_module_bloom_level(module_dict: dict[str, Any]) -> str | None:
    objectives = module_dict.get("objectives") or []
    for objective in objectives:
        bloom = objective.get("bloom_level")
        if bloom:
            return str(bloom)
    return None


def _resolve_module_bloom_level_from_objectives(module: CourseModule) -> str | None:
    for objective in module.objectives:
        bloom = getattr(objective, "bloom_level", None)
        if bloom is not None:
            return getattr(bloom, "value", str(bloom))
    return None


def _normalize_beat_type(value: Any) -> BeatType:
    if isinstance(value, BeatType):
        return value
    try:
        return BeatType(str(value))
    except Exception:
        return BeatType.TEACH


def _unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for value in values:
        if not value or value in seen:
            continue
        seen.add(value)
        ordered.append(value)
    return ordered
