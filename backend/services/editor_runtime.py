"""Server-owned editor runtime over canonical package projections."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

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
    resolve_module_projection,
    resolve_section_projection,
)
from backend.services.versioning import create_version


async def get_module_projection(
    db: AsyncSession,
    material_id: uuid.UUID,
    module_id: uuid.UUID,
) -> dict[str, Any]:
    module = await _get_material_module(db, material_id, module_id)
    return resolve_module_projection(module)


async def get_section_projection(
    db: AsyncSession,
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    locator: str,
) -> dict[str, Any]:
    module = await _get_material_module(db, material_id, module_id)
    return resolve_section_projection(module, locator)


async def apply_presentation_patch(
    db: AsyncSession,
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    patch_ops: list[dict[str, Any]],
    *,
    reason: str | None = None,
    actor: str = "editor_runtime",
    version_source: str = "user",
    snapshot_before_apply: bool = True,
) -> dict[str, Any]:
    material = await _get_material(db, material_id)
    module = await _get_material_module(db, material_id, module_id)
    _ensure_presentation_patch_allowed(material, module)

    existing_ops = list(module.overlay_ops_json or [])
    next_ops = existing_ops + list(patch_ops or [])

    if snapshot_before_apply:
        await create_version(db, module.id, source=version_source)

    _apply_module_overlay_state(module, next_ops)
    await db.flush()
    _record_last_presentation_edit(
        material,
        module,
        reason=reason,
        actor=actor,
        overlay_count=len(next_ops),
        has_any_overlays=await _material_has_any_overlays(
            db,
            material.id,
            current_module_id=module.id,
            current_module_has_overlays=bool(next_ops),
        ),
    )

    await db.commit()
    await db.refresh(module)
    return resolve_module_projection(module)


async def replace_module_projection_content(
    db: AsyncSession,
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    *,
    content_json: dict[str, Any] | None = None,
    content_html: str | None = None,
    content_md: str | None = None,
    reason: str | None = None,
    actor: str = "editor_runtime",
    version_source: str = "user",
    snapshot_before_apply: bool = True,
) -> dict[str, Any]:
    replacement = _coerce_document_json(
        content_json=content_json,
        content_html=content_html,
        content_md=content_md,
    )
    return await apply_presentation_patch(
        db,
        material_id,
        module_id,
        [{"op": "replace_document", "document_json": replacement}],
        reason=reason or "Replace module projection content",
        actor=actor,
        version_source=version_source,
        snapshot_before_apply=snapshot_before_apply,
    )


async def replace_module_projection_notes(
    db: AsyncSession,
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    *,
    notes_md: str | None,
    reason: str | None = None,
    actor: str = "editor_runtime",
    version_source: str = "user",
    snapshot_before_apply: bool = True,
) -> dict[str, Any]:
    return await apply_presentation_patch(
        db,
        material_id,
        module_id,
        [{"op": "replace_notes_md", "notes_md": notes_md}],
        reason=reason or "Replace module notes",
        actor=actor,
        version_source=version_source,
        snapshot_before_apply=snapshot_before_apply,
    )


async def replace_module_projection_speaker_notes(
    db: AsyncSession,
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    *,
    speaker_notes_md: str | None,
    reason: str | None = None,
    actor: str = "editor_runtime",
    version_source: str = "user",
    snapshot_before_apply: bool = True,
) -> dict[str, Any]:
    return await apply_presentation_patch(
        db,
        material_id,
        module_id,
        [{"op": "replace_speaker_notes", "speaker_notes_md": speaker_notes_md}],
        reason=reason or "Replace module speaker notes",
        actor=actor,
        version_source=version_source,
        snapshot_before_apply=snapshot_before_apply,
    )


async def reset_module_overlays(
    db: AsyncSession,
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    *,
    reason: str | None = None,
    actor: str = "editor_runtime",
    version_source: str = "user",
    snapshot_before_apply: bool = True,
) -> dict[str, Any]:
    material = await _get_material(db, material_id)
    module = await _get_material_module(db, material_id, module_id)
    _ensure_presentation_patch_allowed(material, module)

    if snapshot_before_apply:
        await create_version(db, module.id, source=version_source)
    _apply_module_overlay_state(module, [])
    await db.flush()
    _record_last_presentation_edit(
        material,
        module,
        reason=reason,
        actor=actor,
        overlay_count=0,
        has_any_overlays=await _material_has_any_overlays(
            db,
            material.id,
            current_module_id=module.id,
            current_module_has_overlays=False,
        ),
    )

    await db.commit()
    await db.refresh(module)
    return resolve_module_projection(module)


def _coerce_document_json(
    *,
    content_json: dict[str, Any] | None,
    content_html: str | None,
    content_md: str | None,
) -> dict[str, Any]:
    if content_json is not None:
        return content_json
    if content_html is not None:
        return html_to_document_json(content_html)
    if content_md is not None:
        return html_to_document_json(_md_to_html(content_md))
    raise ValueError("At least one of content_json, content_html or content_md is required")


def _apply_module_overlay_state(
    module: MaterialModule,
    overlay_ops: list[dict[str, Any]],
) -> None:
    base_document = module.base_content_json or module.content_json or {"version": 1, "blocks": []}
    base_notes_md = module.base_notes_md if module.base_notes_md is not None else module.notes_md
    base_speaker_notes_md = (
        module.base_speaker_notes_md
        if module.base_speaker_notes_md is not None
        else module.speaker_notes_md
    )
    resolved_document = apply_overlay_ops(base_document, overlay_ops)
    resolved_notes_md = apply_notes_overlay_ops(base_notes_md, overlay_ops)
    resolved_speaker_notes_md = apply_speaker_notes_overlay_ops(base_speaker_notes_md, overlay_ops)

    module.overlay_ops_json = list(overlay_ops)
    module.content_json = resolved_document
    module.content_html = document_json_to_html(resolved_document)
    module.content_md = document_json_to_markdown(resolved_document)
    module.notes_md = resolved_notes_md
    module.speaker_notes_md = resolved_speaker_notes_md
    module.projection_version = max(int(module.projection_version or 1), 1) + 1
    module.is_manually_edited = bool(overlay_ops)


async def _get_material(db: AsyncSession, material_id: uuid.UUID) -> Material:
    material = await db.get(Material, material_id)
    if material is None:
        raise ValueError(f"Material {material_id} not found")
    return material


async def _get_material_module(
    db: AsyncSession,
    material_id: uuid.UUID,
    module_id: uuid.UUID,
) -> MaterialModule:
    result = await db.execute(
        select(MaterialModule).where(
            MaterialModule.id == module_id,
            MaterialModule.material_id == material_id,
        )
    )
    module = result.scalar_one_or_none()
    if module is None:
        raise ValueError(f"Module {module_id} not found for material {material_id}")
    return module


def _ensure_presentation_patch_allowed(material: Material, module: MaterialModule) -> None:
    if not material.package_id:
        raise RuntimeError(
            f"Material {material.id} has no canonical package and cannot use overlay-backed presentation edits"
        )
    if not module.canonical_module_id:
        raise RuntimeError(
            f"Module {module.id} has no canonical_module_id and cannot use overlay-backed presentation edits"
        )
    if (material.generation_stats or {}).get("canonical_projection_dirty"):
        reasons = (material.generation_stats or {}).get("canonical_projection_dirty_reasons") or []
        reason_text = ", ".join(reasons) if reasons else "manual projection edits"
        raise RuntimeError(
            "Presentation patch is blocked because the material projection diverged "
            f"from the canonical package: {reason_text}"
        )


def _record_last_presentation_edit(
    material: Material,
    module: MaterialModule,
    *,
    reason: str | None,
    actor: str,
    overlay_count: int,
    has_any_overlays: bool,
) -> None:
    stats = dict(material.generation_stats or {})
    stats["has_presentation_overlays"] = has_any_overlays
    stats["last_presentation_edit"] = {
        "module_id": str(module.id),
        "canonical_module_id": module.canonical_module_id,
        "reason": (reason or "").strip(),
        "actor": actor,
        "overlay_count": overlay_count,
    }
    material.generation_stats = stats


async def _material_has_any_overlays(
    db: AsyncSession,
    material_id: uuid.UUID,
    *,
    current_module_id: uuid.UUID,
    current_module_has_overlays: bool,
) -> bool:
    if current_module_has_overlays:
        return True

    result = await db.execute(
        select(MaterialModule.overlay_ops_json).where(
            MaterialModule.material_id == material_id,
            MaterialModule.id != current_module_id,
        )
    )
    return any(bool(item[0]) for item in result.all())
