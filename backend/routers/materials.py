"""Material CRUD, generation progress, structure, modules, and export endpoints."""

import uuid

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from backend.dependencies import DB, CurrentUser, MinIO
from backend.schemas.material import (
    BeatImageCandidateRead,
    BeatImageCandidatesResponse,
    BeatVisualAssetUpdateRequest,
    CourseEditRequest,
    CourseEditResponse,
    CoverageResult,
    GenerateBlockRequest,
    GenerateBlockResponse,
    MaterialCanonicalStateRead,
    MaterialRead,
    MaterialUpdate,
    MergeModulesRequest,
    ModuleCreate,
    ModuleNotesOverlayRequest,
    ModuleProjectionRead,
    ModuleRead,
    ModuleReorder,
    ModuleSpeakerNotesOverlayRequest,
    ModuleUpdate,
    ModuleVersionRead,
    ModuleVersionSummary,
    PresentationPatchRequest,
    RegenerateModuleAcceptedResponse,
    RegenerateRequest,
    RegenerateSectionRequest,
    RegenerateSectionResponse,
    RenameModuleRequest,
    RestoreVersionRequest,
    SectionProjectionRead,
    SetModuleBloomTargetRequest,
    SplitModuleRequest,
    StructureModify,
    StructureRead,
)
from backend.services.versioning import (
    create_version as svc_create_version,
)
from backend.services.versioning import (
    get_version as svc_get_version,
)
from backend.services.versioning import (
    get_versions as svc_get_versions,
)
from backend.services.versioning import (
    restore_version as svc_restore_version,
)

router = APIRouter(prefix="/api/v1/materials", tags=["materials"])

_CANONICAL_MODULE_UPDATE_FIELDS = {
    "title",
    "content_md",
    "content_html",
    "content_json",
    "notes_md",
    "speaker_notes_md",
}

_MANUAL_DIRTY_REASON_BY_ACTION = {
    "modify_structure": "manual_dirty:structure_modify_not_representable_in_v15",
    "create_module": "manual_dirty:create_module_not_representable_in_v15",
    "delete_module": "manual_dirty:delete_module_not_representable_in_v15",
    "reorder_modules": "manual_dirty:reorder_modules_not_representable_in_v15",
    "update_module_fields": "manual_dirty:update_module_fields_not_representable_in_v15",
    "restore_module_version": "manual_dirty:restore_version_fields_not_representable_in_v15",
    "legacy_regenerate_module": "manual_dirty:legacy_regenerate_module_runtime",
}


# ----- Material CRUD -----

@router.get("/{material_id}", response_model=MaterialRead)
async def get_material(material_id: uuid.UUID, user: CurrentUser, db: DB):
    material = await _get_user_material(db, material_id, user.id)
    return material


@router.get("/{material_id}/canonical-state", response_model=MaterialCanonicalStateRead)
async def get_material_canonical_state(material_id: uuid.UUID, user: CurrentUser, db: DB):
    material = await _get_user_material(db, material_id, user.id)
    from backend.services.material_canonical_store import get_material_canonical_state as load_state

    state = await load_state(db, material.id)

    if state is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Canonical state not found for material",
        )
    return state


@router.post("/{material_id}/course-edit", response_model=CourseEditResponse)
async def apply_course_edit(
    material_id: uuid.UUID,
    body: CourseEditRequest,
    user: CurrentUser,
    db: DB,
):
    material = await _get_user_material(db, material_id, user.id)
    return await _apply_material_course_edit_or_raise(
        db=db,
        material=material,
        operation_type=body.operation_type,
        params=body.params,
        reason=body.reason,
        actor=f"user:{user.id}",
    )


@router.put("/{material_id}", response_model=MaterialRead)
async def update_material(
    material_id: uuid.UUID, body: MaterialUpdate, user: CurrentUser, db: DB
):
    material = await _get_user_material(db, material_id, user.id)
    update_data = body.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(material, key, value)
    await db.commit()
    await db.refresh(material)
    return material


@router.delete("/{material_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_material(material_id: uuid.UUID, user: CurrentUser, db: DB):
    material = await _get_user_material(db, material_id, user.id)
    await db.delete(material)
    await db.commit()


# ----- Structure -----

@router.get("/{material_id}/structure", response_model=StructureRead)
async def get_structure(material_id: uuid.UUID, user: CurrentUser, db: DB):
    material = await _get_user_material(db, material_id, user.id)

    # If structure already computed, return it
    if material.proposed_structure and material.proposed_structure.get("modules"):
        return StructureRead(modules=material.proposed_structure["modules"])

    # Build structure on demand
    from backend.services.structure_builder import build_structure
    result = await build_structure(db, material_id)
    return StructureRead(modules=result.get("modules", []))


@router.post("/{material_id}/structure/approve", status_code=status.HTTP_202_ACCEPTED)
async def approve_structure(material_id: uuid.UUID, user: CurrentUser, db: DB):
    material = await _get_user_material(db, material_id, user.id)

    if material.status != "awaiting_approval":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Material status is '{material.status}', expected 'awaiting_approval'",
        )

    material.status = "generating"
    await db.commit()

    # Enqueue ARQ job for content generation
    from arq.connections import ArqRedis, create_pool

    from backend.config import get_settings
    from backend.worker import _redis_settings_from_url

    pool: ArqRedis = await create_pool(
        _redis_settings_from_url(get_settings().arq_redis_url)
    )
    job = await pool.enqueue_job("generate_material", str(material.id))
    await pool.aclose()

    return {"job_id": job.job_id, "status": "generating"}


@router.post("/{material_id}/structure/modify", response_model=StructureRead)
async def modify_structure(
    material_id: uuid.UUID, body: StructureModify, user: CurrentUser, db: DB
):
    material = await _get_user_material(db, material_id, user.id)
    current_modules = ((material.proposed_structure or {}).get("modules")) or []

    # Save the user-modified structure and re-run validation
    material.proposed_structure = {"modules": body.modules, "warnings": []}
    material.module_count = len(body.modules)
    material.status = "awaiting_approval"
    if current_modules != body.modules:
        _mark_manual_dirty_projection(material, action="modify_structure")
    await db.commit()
    return StructureRead(modules=body.modules)


# ----- Progress & Coverage -----

@router.get("/{material_id}/progress")
async def material_progress(material_id: uuid.UUID, user: CurrentUser, db: DB):
    """SSE stream for material generation progress via Redis Pub/Sub."""
    _ = await _get_user_material(db, material_id, user.id)

    from backend.services.sse import MATERIAL_PROGRESS_CHANNEL, subscribe_progress

    return StreamingResponse(
        subscribe_progress(MATERIAL_PROGRESS_CHANNEL, material_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/{material_id}/coverage", response_model=CoverageResult)
async def check_coverage(material_id: uuid.UUID, user: CurrentUser, db: DB):
    _ = await _get_user_material(db, material_id, user.id)
    from backend.services.quality_gate import check_coverage as run_quality_gate

    report = await run_quality_gate(db, material_id)
    return CoverageResult(**report)


# ----- Resume generation -----

@router.post("/{material_id}/resume", status_code=status.HTTP_202_ACCEPTED)
async def resume_generation(material_id: uuid.UUID, user: CurrentUser, db: DB):
    material = await _get_user_material(db, material_id, user.id)
    if material.status != "error":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Can only resume materials in error state",
        )
    material.status = "generating"
    material.error_message = None
    await db.commit()

    # Enqueue ARQ job — content generator auto-skips completed modules
    from arq.connections import ArqRedis, create_pool

    from backend.config import get_settings
    from backend.worker import _redis_settings_from_url

    pool: ArqRedis = await create_pool(
        _redis_settings_from_url(get_settings().arq_redis_url)
    )
    job = await pool.enqueue_job("generate_material", str(material.id))
    await pool.aclose()

    return {"job_id": job.job_id, "status": "generating"}


# ----- Export -----

@router.post("/{material_id}/export", status_code=status.HTTP_202_ACCEPTED)
async def export_material(
    material_id: uuid.UUID, body: dict, user: CurrentUser, db: DB, minio: MinIO
):
    material = await _get_user_material(db, material_id, user.id)
    export_format = body.get("format", "pdf")

    valid_formats = {"pdf", "pptx", "docx", "html5", "scorm12", "scorm2004"}
    if export_format not in valid_formats:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported format '{export_format}'. Valid: {', '.join(sorted(valid_formats))}",
        )

    if material.status != "ready":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Material must be in 'ready' state (currently: '{material.status}')",
        )

    if (
        export_format in {"pptx", "scorm12", "scorm2004"}
        and material.package_id
        and (material.generation_stats or {}).get("canonical_projection_dirty")
    ):
        reasons = (material.generation_stats or {}).get("canonical_projection_dirty_reasons") or []
        reason_text = ", ".join(reasons) if reasons else "manual projection edits"
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Canonical export is blocked because the material projection diverged "
                f"from the persisted V15 package: {reason_text}"
            ),
        )

    from backend.services.assembler import assemble_export

    result = await assemble_export(
        db=db,
        minio_client=minio,
        material_id=material_id,
        user_id=user.id,
        export_format=export_format,
    )
    return result


@router.get("/exports/{export_id}")
async def get_export_status(export_id: uuid.UUID, user: CurrentUser, db: DB):
    from backend.models.export import Export
    export = await db.get(Export, export_id)
    if export is None or export.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Export not found"
        )
    return {
        "export_id": str(export.id),
        "format": export.format,
        "status": export.status,
        "file_size": export.file_size_bytes,
        "error_message": export.error_message,
        "created_at": export.created_at.isoformat() if export.created_at else None,
        "completed_at": export.completed_at.isoformat() if export.completed_at else None,
    }


@router.get("/exports/{export_id}/download")
async def download_export(
    export_id: uuid.UUID, user: CurrentUser, db: DB, minio: MinIO
):
    from fastapi.responses import RedirectResponse

    from backend.models.export import Export

    export = await db.get(Export, export_id)
    if export is None or export.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Export not found"
        )
    if export.status != "ready" or not export.minio_path:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Export is not ready (status: '{export.status}')",
        )

    from backend.services.assembler import _get_download_url

    download_url = await _get_download_url(minio, export.minio_path)

    # Increment download count
    export.download_count = (export.download_count or 0) + 1
    await db.commit()

    return RedirectResponse(url=download_url, status_code=302)


# ----- Brand settings -----

@router.get("/{material_id}/brand")
async def get_brand(material_id: uuid.UUID, user: CurrentUser, db: DB):
    material = await _get_user_material(db, material_id, user.id)
    return material.brand_settings or {}


@router.put("/{material_id}/brand")
async def update_brand(
    material_id: uuid.UUID, body: dict, user: CurrentUser, db: DB
):
    material = await _get_user_material(db, material_id, user.id)
    material.brand_settings = body
    await db.commit()
    return material.brand_settings


@router.post("/{material_id}/logo")
async def upload_logo(
    material_id: uuid.UUID, user: CurrentUser, db: DB, minio: MinIO
):
    """Upload a logo image for the material's brand settings.

    Expects multipart/form-data with a 'file' field.
    """
    # This endpoint is registered but needs the UploadFile parameter
    # to be handled by FastAPI's form parsing. For now, we return
    # instructions — the actual upload will use the generic file upload.
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="Use PUT /brand with logo_url field for now",
    )


# ----- Modules CRUD -----

@router.get("/{material_id}/modules", response_model=list[ModuleRead])
async def list_modules(material_id: uuid.UUID, user: CurrentUser, db: DB):
    _ = await _get_user_material(db, material_id, user.id)
    from backend.models.material import MaterialModule
    stmt = (
        select(MaterialModule)
        .where(MaterialModule.material_id == material_id)
        .order_by(MaterialModule.order_index)
    )
    result = await db.execute(stmt)
    return result.scalars().all()


@router.post(
    "/{material_id}/modules",
    response_model=ModuleRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_module(
    material_id: uuid.UUID, body: ModuleCreate, user: CurrentUser, db: DB
):
    material = await _get_user_material(db, material_id, user.id)
    from backend.models.material import MaterialModule
    # Get the next order index
    stmt = (
        select(MaterialModule.order_index)
        .where(MaterialModule.material_id == material_id)
        .order_by(MaterialModule.order_index.desc())
        .limit(1)
    )
    result = await db.execute(stmt)
    last_index = result.scalar_one_or_none()

    module = MaterialModule(
        material_id=material_id,
        order_index=0 if last_index is None else last_index + 1,
        title=body.title,
        content_md=body.content_md,
        is_manually_edited=True,
    )
    db.add(module)
    await db.flush()
    material.module_count = (material.module_count or 0) + 1
    _mark_manual_dirty_projection(
        material,
        action="create_module",
        module=module,
    )
    await db.commit()
    await db.refresh(module)
    return module


@router.post(
    "/{material_id}/modules/merge",
    response_model=CourseEditResponse,
)
async def merge_modules(
    material_id: uuid.UUID,
    body: MergeModulesRequest,
    user: CurrentUser,
    db: DB,
):
    material = await _get_user_material(db, material_id, user.id)
    for module_id in body.module_ids:
        await _get_module(db, material_id, module_id)
    return await _apply_material_course_edit_or_raise(
        db=db,
        material=material,
        operation_type="merge_modules",
        params={"module_ids": [str(module_id) for module_id in body.module_ids]},
        reason=body.reason or "Modules merged via editor",
        actor=f"user:{user.id}",
    )


@router.get("/{material_id}/modules/{module_id}", response_model=ModuleRead)
async def get_module(
    material_id: uuid.UUID, module_id: uuid.UUID, user: CurrentUser, db: DB
):
    _ = await _get_user_material(db, material_id, user.id)
    module = await _get_module(db, material_id, module_id)
    return module


@router.post(
    "/{material_id}/modules/{module_id}/split",
    response_model=CourseEditResponse,
)
async def split_module(
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    body: SplitModuleRequest,
    user: CurrentUser,
    db: DB,
):
    material = await _get_user_material(db, material_id, user.id)
    module = await _get_module(db, material_id, module_id)
    return await _apply_material_course_edit_or_raise(
        db=db,
        material=material,
        operation_type="split_module",
        params={
            "module_id": str(module.id),
            "split_after_beat_idx": body.split_after_beat_idx,
        },
        reason=body.reason or "Module split via editor",
        actor=f"user:{user.id}",
    )


@router.put(
    "/{material_id}/modules/{module_id}/title",
    response_model=CourseEditResponse,
)
async def rename_module(
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    body: RenameModuleRequest,
    user: CurrentUser,
    db: DB,
):
    material = await _get_user_material(db, material_id, user.id)
    module = await _get_module(db, material_id, module_id)
    return await _apply_material_course_edit_or_raise(
        db=db,
        material=material,
        operation_type="rename_module",
        params={
            "module_id": str(module.id),
            "new_title": body.title.strip(),
        },
        reason=body.reason or "Module title updated via editor",
        actor=f"user:{user.id}",
    )


@router.put(
    "/{material_id}/modules/{module_id}/bloom-target",
    response_model=CourseEditResponse,
)
async def set_module_bloom_target(
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    body: SetModuleBloomTargetRequest,
    user: CurrentUser,
    db: DB,
):
    material = await _get_user_material(db, material_id, user.id)
    module = await _get_module(db, material_id, module_id)
    return await _apply_material_course_edit_or_raise(
        db=db,
        material=material,
        operation_type="set_module_bloom_target",
        params={
            "module_id": str(module.id),
            "bloom_level": body.bloom_level,
        },
        reason=body.reason or "Module Bloom target updated via editor",
        actor=f"user:{user.id}",
    )


@router.get(
    "/{material_id}/beats/{beat_id}/image-candidates",
    response_model=BeatImageCandidatesResponse,
)
async def get_beat_image_candidates(
    material_id: uuid.UUID,
    beat_id: str,
    user: CurrentUser,
    db: DB,
):
    _ = await _get_user_material(db, material_id, user.id)
    from backend.services.material_generation_runtime import get_material_beat_image_candidates

    try:
        payload = await get_material_beat_image_candidates(
            db=db,
            material_id=material_id,
            beat_id=beat_id,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return BeatImageCandidatesResponse(
        module_idx=payload["module_idx"],
        module_id=payload["module_id"],
        beat=payload["beat"],
        candidates=[
            BeatImageCandidateRead(
                **candidate,
                content_url=_material_image_asset_content_path(
                    material_id,
                    candidate["document_image_asset_id"],
                ),
            )
            for candidate in payload["candidates"]
        ],
        visual_asset_warnings=payload["visual_asset_warnings"],
    )


@router.put(
    "/{material_id}/beats/{beat_id}/visual-asset",
    response_model=CourseEditResponse,
)
async def replace_beat_visual_asset(
    material_id: uuid.UUID,
    beat_id: str,
    body: BeatVisualAssetUpdateRequest,
    user: CurrentUser,
    db: DB,
):
    material = await _get_user_material(db, material_id, user.id)
    return await _apply_material_course_edit_or_raise(
        db=db,
        material=material,
        operation_type="replace_beat_visual_asset",
        params={
            "beat_id": beat_id,
            "document_image_asset_id": str(body.document_image_asset_id),
            "caption": body.caption,
            "alt_text": body.alt_text,
        },
        reason=body.reason or "Beat visual asset replaced via editor",
        actor=f"user:{user.id}",
    )


@router.delete(
    "/{material_id}/beats/{beat_id}/visual-asset",
    response_model=CourseEditResponse,
)
async def suppress_beat_visual_asset(
    material_id: uuid.UUID,
    beat_id: str,
    user: CurrentUser,
    db: DB,
):
    material = await _get_user_material(db, material_id, user.id)
    return await _apply_material_course_edit_or_raise(
        db=db,
        material=material,
        operation_type="suppress_beat_visual_asset",
        params={"beat_id": beat_id},
        reason="Beat visual asset suppressed via editor",
        actor=f"user:{user.id}",
    )


@router.post(
    "/{material_id}/beats/{beat_id}/visual-asset/auto",
    response_model=CourseEditResponse,
)
async def enable_auto_beat_visual_asset(
    material_id: uuid.UUID,
    beat_id: str,
    user: CurrentUser,
    db: DB,
):
    material = await _get_user_material(db, material_id, user.id)
    return await _apply_material_course_edit_or_raise(
        db=db,
        material=material,
        operation_type="enable_auto_beat_visual_asset",
        params={"beat_id": beat_id},
        reason="Beat visual asset auto-selection re-enabled via editor",
        actor=f"user:{user.id}",
    )


@router.get("/{material_id}/image-assets/{document_image_asset_id}/content")
async def get_material_image_asset_content(
    material_id: uuid.UUID,
    document_image_asset_id: uuid.UUID,
    user: CurrentUser,
    db: DB,
    minio: MinIO,
):
    material = await _get_user_material(db, material_id, user.id)
    from fastapi.responses import RedirectResponse

    from backend.services.material_generation_runtime import (
        _load_document_image_asset_for_material_scope,
    )
    from backend.services.visual_asset_resolver import resolve_visual_asset_ref

    try:
        _ = await _load_document_image_asset_for_material_scope(
            db=db,
            material=material,
            document_image_asset_id=document_image_asset_id,
        )
        resolved = await resolve_visual_asset_ref(
            db=db,
            minio=minio,
            ref_or_id=str(document_image_asset_id),
            include_presigned_url=True,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    if not resolved.presigned_url:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Visual asset content URL not available",
        )
    return RedirectResponse(url=resolved.presigned_url, status_code=302)


@router.put(
    "/{material_id}/modules/{module_id}/notes",
    response_model=ModuleProjectionRead,
)
async def replace_module_notes(
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    body: ModuleNotesOverlayRequest,
    user: CurrentUser,
    db: DB,
):
    _ = await _get_user_material(db, material_id, user.id)
    _ = await _get_module(db, material_id, module_id)
    from backend.services.editor_runtime import (
        replace_module_projection_notes as svc_replace_module_projection_notes,
    )

    try:
        return await svc_replace_module_projection_notes(
            db=db,
            material_id=material_id,
            module_id=module_id,
            notes_md=body.notes_md,
            reason=body.reason,
            actor=f"user:{user.id}",
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.put(
    "/{material_id}/modules/{module_id}/speaker-notes",
    response_model=ModuleProjectionRead,
)
async def replace_module_speaker_notes(
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    body: ModuleSpeakerNotesOverlayRequest,
    user: CurrentUser,
    db: DB,
):
    _ = await _get_user_material(db, material_id, user.id)
    _ = await _get_module(db, material_id, module_id)
    from backend.services.editor_runtime import (
        replace_module_projection_speaker_notes as svc_replace_module_projection_speaker_notes,
    )

    try:
        return await svc_replace_module_projection_speaker_notes(
            db=db,
            material_id=material_id,
            module_id=module_id,
            speaker_notes_md=body.speaker_notes_md,
            reason=body.reason,
            actor=f"user:{user.id}",
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get(
    "/{material_id}/modules/{module_id}/projection",
    response_model=ModuleProjectionRead,
)
async def get_module_projection(
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    user: CurrentUser,
    db: DB,
):
    _ = await _get_user_material(db, material_id, user.id)
    from backend.services.editor_runtime import get_module_projection as svc_get_module_projection

    try:
        return await svc_get_module_projection(db, material_id, module_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/{material_id}/modules/{module_id}/sections/{locator}/projection",
    response_model=SectionProjectionRead,
)
async def get_section_projection(
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    locator: str,
    user: CurrentUser,
    db: DB,
):
    _ = await _get_user_material(db, material_id, user.id)
    from backend.services.editor_runtime import get_section_projection as svc_get_section_projection

    try:
        return await svc_get_section_projection(db, material_id, module_id, locator)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.put("/{material_id}/modules/{module_id}", response_model=ModuleRead)
async def update_module(
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    body: ModuleUpdate,
    user: CurrentUser,
    db: DB,
):
    material = await _get_user_material(db, material_id, user.id)
    module = await _get_module(db, material_id, module_id)
    update_data = body.model_dump(exclude_unset=True)
    if not update_data:
        return module

    supported_update_data, manual_update_data = _partition_module_update_fields(update_data)
    used_canonical_runtime = False

    if material.package_id and supported_update_data and not module.canonical_module_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Canonical module update is blocked because this module is missing "
                "canonical package linkage"
            ),
        )

    if (
        material.package_id
        and supported_update_data
        and (material.generation_stats or {}).get("canonical_projection_dirty")
    ):
        reasons = (material.generation_stats or {}).get("canonical_projection_dirty_reasons") or []
        reason_text = ", ".join(reasons) if reasons else "manual projection edits"
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Canonical module update is blocked because the material projection "
                f"diverged from the persisted V15 package: {reason_text}"
            ),
        )

    if _should_route_supported_canonical_module_update(material, module, supported_update_data):
        used_canonical_runtime = True
        from backend.services.editor_runtime import (
            replace_module_projection_content,
            replace_module_projection_notes,
            replace_module_projection_speaker_notes,
        )

        try:
            snapshot_taken = False
            if manual_update_data:
                await svc_create_version(db, module_id, source="user")
                snapshot_taken = True

            if "title" in supported_update_data:
                await _apply_material_course_edit_or_raise(
                    db=db,
                    material=material,
                    operation_type="rename_module",
                    params={
                        "module_id": str(module.id),
                        "new_title": supported_update_data["title"],
                    },
                    reason="Module title updated via editor",
                    actor="materials_update_module",
                )

            if any(
                field in supported_update_data
                for field in {"content_md", "content_html", "content_json"}
            ):
                await replace_module_projection_content(
                    db=db,
                    material_id=material.id,
                    module_id=module.id,
                    content_json=supported_update_data.get("content_json"),
                    content_html=supported_update_data.get("content_html"),
                    content_md=supported_update_data.get("content_md"),
                    reason="Module content updated via editor",
                    actor="materials_update_module",
                    snapshot_before_apply=not snapshot_taken,
                )
                snapshot_taken = True

            if "notes_md" in supported_update_data:
                await replace_module_projection_notes(
                    db=db,
                    material_id=material.id,
                    module_id=module.id,
                    notes_md=supported_update_data.get("notes_md"),
                    reason="Module notes updated via editor",
                    actor="materials_update_module",
                    snapshot_before_apply=not snapshot_taken,
                )
                snapshot_taken = True

            if "speaker_notes_md" in supported_update_data:
                await replace_module_projection_speaker_notes(
                    db=db,
                    material_id=material.id,
                    module_id=module.id,
                    speaker_notes_md=supported_update_data.get("speaker_notes_md"),
                    reason="Module speaker notes updated via editor",
                    actor="materials_update_module",
                    snapshot_before_apply=not snapshot_taken,
                )
                snapshot_taken = True
        except RuntimeError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        if not manual_update_data:
            refreshed_module = await _get_module(db, material_id, module_id)
            return refreshed_module
        module = await _get_module(db, material_id, module_id)
        update_data = manual_update_data

    # Snapshot current content as a new version before applying changes
    if not used_canonical_runtime:
        await svc_create_version(db, module_id, source="user")

    # If content_html is provided without content_md, keep existing content_md
    # If content_md is provided without content_html, auto-generate content_html
    if "content_md" in update_data and "content_html" not in update_data:
        from backend.services.assembler import _md_to_html
        update_data["content_html"] = _md_to_html(update_data["content_md"] or "")

    if "content_json" in update_data:
        from backend.services.document_converter import document_json_to_html
        update_data["content_html"] = document_json_to_html(update_data["content_json"])

    for key, value in update_data.items():
        setattr(module, key, value)
    module.is_manually_edited = True
    _mark_manual_dirty_projection(
        material,
        action="update_module_fields",
        module=module,
        fields=sorted(update_data.keys()),
    )
    await db.commit()
    await db.refresh(module)
    return module


@router.post(
    "/{material_id}/modules/{module_id}/presentation-patch",
    response_model=ModuleProjectionRead,
)
async def apply_presentation_patch(
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    body: PresentationPatchRequest,
    user: CurrentUser,
    db: DB,
):
    _ = await _get_user_material(db, material_id, user.id)
    from backend.services.editor_runtime import (
        apply_presentation_patch as svc_apply_presentation_patch,
    )

    try:
        return await svc_apply_presentation_patch(
            db=db,
            material_id=material_id,
            module_id=module_id,
            patch_ops=[item.model_dump(exclude_none=True) for item in body.patch_ops],
            reason=body.reason,
            actor=f"user:{user.id}",
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.delete(
    "/{material_id}/modules/{module_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def delete_module(
    material_id: uuid.UUID, module_id: uuid.UUID, user: CurrentUser, db: DB
):
    material = await _get_user_material(db, material_id, user.id)
    module = await _get_module(db, material_id, module_id)
    from backend.models.material import MaterialModule

    result = await db.execute(
        select(MaterialModule)
        .where(
            MaterialModule.material_id == material_id,
            MaterialModule.id != module_id,
        )
        .order_by(MaterialModule.order_index)
    )
    remaining_modules = list(result.scalars().all())

    await db.delete(module)
    for idx, row in enumerate(remaining_modules):
        row.order_index = idx
    material.module_count = len(remaining_modules)
    _mark_manual_dirty_projection(
        material,
        action="delete_module",
        module=module,
    )
    await db.commit()


@router.patch("/{material_id}/modules/reorder", status_code=status.HTTP_204_NO_CONTENT)
async def reorder_modules(
    material_id: uuid.UUID, body: ModuleReorder, user: CurrentUser, db: DB
):
    material = await _get_user_material(db, material_id, user.id)
    from backend.models.material import MaterialModule
    result = await db.execute(
        select(MaterialModule)
        .where(MaterialModule.material_id == material_id)
        .order_by(MaterialModule.order_index)
    )
    modules = list(result.scalars().all())
    current_order = [module.id for module in modules]
    requested_order = list(body.order)

    if set(requested_order) != set(current_order) or len(requested_order) != len(current_order):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Module reorder payload must include every module exactly once",
        )

    if requested_order == current_order:
        return

    by_id = {module.id: module for module in modules}
    for idx, module_id_item in enumerate(requested_order):
        by_id[module_id_item].order_index = idx

    _mark_manual_dirty_projection(
        material,
        action="reorder_modules",
    )
    await db.commit()


# ----- Module regeneration -----

@router.post(
    "/{material_id}/modules/{module_id}/regenerate",
    response_model=RegenerateModuleAcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def regenerate_module(
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    body: RegenerateRequest,
    user: CurrentUser,
    db: DB,
):
    material = await _get_user_material(db, material_id, user.id)
    module = await _get_module(db, material_id, module_id)
    has_canonical_package = bool(material.package_id)
    projection_is_dirty = bool((material.generation_stats or {}).get("canonical_projection_dirty"))

    if has_canonical_package and projection_is_dirty:
        reasons = (material.generation_stats or {}).get("canonical_projection_dirty_reasons") or []
        reason_text = ", ".join(reasons) if reasons else "manual projection edits"
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Canonical module regeneration is blocked because the material projection "
                f"diverged from the persisted V15 package: {reason_text}"
            ),
        )

    if has_canonical_package and not module.canonical_module_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Canonical module regeneration is blocked because this module is missing "
                "canonical package linkage"
            ),
        )

    # Snapshot current content before the async job mutates either canonical or legacy state.
    from backend.services.versioning import create_version as svc_create_version
    await svc_create_version(db, module_id, source="user")

    if not has_canonical_package:
        module.content_md = None
        module.is_manually_edited = False
        _mark_manual_dirty_projection(
            material,
            action="legacy_regenerate_module",
            module=module,
        )
    await db.commit()

    # Enqueue ARQ job
    from arq.connections import ArqRedis, create_pool

    from backend.config import get_settings
    from backend.worker import _redis_settings_from_url

    pool: ArqRedis = await create_pool(
        _redis_settings_from_url(get_settings().arq_redis_url)
    )
    job = await pool.enqueue_job(
        "regenerate_single_module",
        str(material_id),
        str(module_id),
        body.model_dump(exclude_none=True),
    )
    await pool.aclose()

    return {
        "job_id": job.job_id,
        "module_id": module.id,
        **body.model_dump(),
    }


# ----- Section-level regeneration (synchronous) -----

@router.post(
    "/{material_id}/modules/{module_id}/regenerate-section",
    response_model=RegenerateSectionResponse,
)
async def regenerate_section(
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    body: RegenerateSectionRequest,
    user: CurrentUser,
    db: DB,
):
    """Regenerate a single section of a module using AI.

    This is synchronous (not an ARQ job) since a section is ~200-800 words
    and the LLM response takes 3-8 seconds.
    """
    material = await _get_user_material(db, material_id, user.id)
    module = await _get_module(db, material_id, module_id)

    from backend.services.content_generator import regenerate_section as svc_regenerate_section

    new_section_md = await svc_regenerate_section(
        section_markdown=body.section_markdown,
        instructions=body.instructions,
        context_before=body.context_before,
        context_after=body.context_after,
        material_config=material.config,
    )

    # Also provide HTML version for frontend HTML pipeline
    from backend.services.assembler import _md_to_html
    new_section_html = _md_to_html(new_section_md)

    return RegenerateSectionResponse(
        new_section_markdown=new_section_md,
        new_section_html=new_section_html,
    )


# ----- Block generation (editor, synchronous) -----

@router.post(
    "/{material_id}/modules/{module_id}/generate-block",
    response_model=GenerateBlockResponse,
)
async def generate_block_endpoint(
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    body: GenerateBlockRequest,
    user: CurrentUser,
    db: DB,
):
    """Generate a single content block (paragraph, quiz, callout, etc.) via AI.

    Synchronous — typically completes in 3-8 seconds.
    """
    material = await _get_user_material(db, material_id, user.id)
    module = await _get_module(db, material_id, module_id)

    # Load KG entities from the project (top 20 by importance_score)
    kg_summary = None
    try:
        import asyncio

        from backend.services.falkordb import get_entities

        graph_names = [f"kg_{doc_id}" for doc_id in (material.source_document_ids or [])]
        if not graph_names:
            from backend.models.project import ProjectDocument
            stmt = (
                select(ProjectDocument.document_id)
                .where(ProjectDocument.project_id == material.project_id)
            )
            result = await db.execute(stmt)
            graph_names = [f"kg_{row[0]}" for row in result.all()]

        if graph_names:
            entities = await asyncio.to_thread(get_entities, graph_names)
            top_entities = sorted(
                entities,
                key=lambda e: e.get("importance_score", 0.0),
                reverse=True,
            )[:20]
            if top_entities:
                lines = [
                    f"- {e['name']} ({e.get('type', 'concept')}): {(e.get('definition') or '')[:100]}"
                    for e in top_entities
                ]
                kg_summary = "\n".join(lines)
    except Exception:
        pass  # KG context is optional — proceed without it

    from backend.services.content_generator import generate_block

    result = await generate_block(
        block_type=body.block_type,
        instructions=body.instructions,
        section_context=body.section_context,
        document_summary=body.document_summary,
        material_config=material.config,
        kg_summary=kg_summary,
    )

    return GenerateBlockResponse(block=result)


# ----- Module versioning -----

@router.get(
    "/{material_id}/modules/{module_id}/versions",
    response_model=list[ModuleVersionSummary],
)
async def list_module_versions(
    material_id: uuid.UUID, module_id: uuid.UUID, user: CurrentUser, db: DB
):
    _ = await _get_user_material(db, material_id, user.id)
    _ = await _get_module(db, material_id, module_id)
    versions = await svc_get_versions(db, module_id)
    return versions


@router.get(
    "/{material_id}/modules/{module_id}/versions/{version_number}",
    response_model=ModuleVersionRead,
)
async def get_module_version(
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    version_number: int,
    user: CurrentUser,
    db: DB,
):
    _ = await _get_user_material(db, material_id, user.id)
    _ = await _get_module(db, material_id, module_id)
    return await svc_get_version(db, module_id, version_number)


@router.post(
    "/{material_id}/modules/{module_id}/restore",
    response_model=ModuleVersionRead,
    status_code=status.HTTP_200_OK,
)
async def restore_module_version(
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    body: RestoreVersionRequest,
    user: CurrentUser,
    db: DB,
):
    material = await _get_user_material(db, material_id, user.id)
    module = await _get_module(db, material_id, module_id)

    if material.package_id and module.canonical_module_id:
        if (material.generation_stats or {}).get("canonical_projection_dirty"):
            reasons = (material.generation_stats or {}).get("canonical_projection_dirty_reasons") or []
            reason_text = ", ".join(reasons) if reasons else "manual projection edits"
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Canonical restore is blocked because the material projection "
                    f"diverged from the persisted V15 package: {reason_text}"
                ),
            )
        version = await svc_get_version(db, module_id, body.version_number)
        restore_requires_manual_dirty, restore_dirty_fields = _restore_version_requires_manual_dirty(
            module,
            version,
        )
        if restore_requires_manual_dirty:
            new_version = await svc_restore_version(db, module_id, body.version_number)
            module.is_manually_edited = True
            _mark_manual_dirty_projection(
                material,
                action="restore_module_version",
                module=module,
                fields=restore_dirty_fields,
                version_number=body.version_number,
            )
            await db.commit()
            return new_version
        await svc_create_version(
            db,
            module_id,
            source="restore",
            content_md=version.content_md,
            content_html=version.content_html,
            content_json=version.content_json,
            notes_md=version.notes_md,
            speaker_notes_md=version.speaker_notes_md,
            assessment=version.assessment,
            restored_from=body.version_number,
        )

        from backend.services.editor_runtime import (
            replace_module_projection_content,
            replace_module_projection_notes,
            replace_module_projection_speaker_notes,
        )

        try:
            await replace_module_projection_content(
                db=db,
                material_id=material_id,
                module_id=module_id,
                content_json=version.content_json,
                content_html=version.content_html,
                content_md=version.content_md,
                reason=f"Restore module version {body.version_number}",
                actor=f"user:{user.id}",
                version_source="restore",
                snapshot_before_apply=False,
            )
            await replace_module_projection_notes(
                db=db,
                material_id=material_id,
                module_id=module_id,
                notes_md=version.notes_md,
                reason=f"Restore module version {body.version_number}",
                actor=f"user:{user.id}",
                version_source="restore",
                snapshot_before_apply=False,
            )
            await replace_module_projection_speaker_notes(
                db=db,
                material_id=material_id,
                module_id=module_id,
                speaker_notes_md=version.speaker_notes_md,
                reason=f"Restore module version {body.version_number}",
                actor=f"user:{user.id}",
                version_source="restore",
                snapshot_before_apply=False,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        versions = await svc_get_versions(db, module_id)
        return versions[0]

    new_version = await svc_restore_version(db, module_id, body.version_number)
    module.is_manually_edited = True
    _mark_manual_dirty_projection(
        material,
        action="restore_module_version",
        module=module,
        version_number=body.version_number,
    )
    await db.commit()
    return new_version


# ----- Helpers -----

async def _get_user_material(db, material_id: uuid.UUID, user_id: uuid.UUID):
    from backend.models.material import Material
    stmt = select(Material).where(
        Material.id == material_id, Material.user_id == user_id
    )
    result = await db.execute(stmt)
    material = result.scalar_one_or_none()
    if material is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Material not found"
        )
    return material


async def _get_module(db, material_id: uuid.UUID, module_id: uuid.UUID):
    from backend.models.material import MaterialModule
    stmt = select(MaterialModule).where(
        MaterialModule.id == module_id, MaterialModule.material_id == material_id
    )
    result = await db.execute(stmt)
    module = result.scalar_one_or_none()
    if module is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Module not found"
        )
    return module


async def _apply_material_course_edit_or_raise(
    *,
    db: DB,
    material,
    operation_type: str,
    params: dict,
    reason: str | None,
    actor: str,
):
    from backend.services.material_generation_runtime import apply_material_course_edit

    try:
        return await apply_material_course_edit(
            db=db,
            material_id=material.id,
            operation_type=operation_type,
            params=params,
            reason=reason,
            actor=actor,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


def _mark_material_projection_dirty(material, reason: str, *, event: dict | None = None) -> None:
    if not getattr(material, "package_id", None):
        return
    stats = dict(material.generation_stats or {})
    reasons = list(stats.get("canonical_projection_dirty_reasons") or [])
    if reason not in reasons:
        reasons.append(reason)
    stats["canonical_projection_dirty"] = True
    stats["canonical_projection_dirty_reasons"] = reasons
    if event:
        events = list(stats.get("canonical_projection_dirty_events") or [])
        normalized_event = {"reason": reason, **event}
        if normalized_event not in events:
            events.append(normalized_event)
        stats["canonical_projection_dirty_events"] = events[-20:]
    material.generation_stats = stats


def _should_route_supported_canonical_module_update(
    material,
    module,
    update_data: dict,
) -> bool:
    return (
        bool(material.package_id)
        and bool(module.canonical_module_id)
        and bool(update_data)
        and set(update_data.keys()).issubset(_CANONICAL_MODULE_UPDATE_FIELDS)
    )


def _partition_module_update_fields(update_data: dict) -> tuple[dict, dict]:
    supported = {
        key: value for key, value in update_data.items() if key in _CANONICAL_MODULE_UPDATE_FIELDS
    }
    manual = {
        key: value for key, value in update_data.items() if key not in _CANONICAL_MODULE_UPDATE_FIELDS
    }
    return supported, manual


def _restore_version_requires_manual_dirty(module, version) -> tuple[bool, list[str]]:
    dirty_fields: list[str] = []
    if version.assessment != module.assessment:
        dirty_fields.append("assessment")
    return bool(dirty_fields), dirty_fields


def _mark_manual_dirty_projection(
    material,
    *,
    action: str,
    module=None,
    fields: list[str] | None = None,
    version_number: int | None = None,
) -> None:
    reason = _MANUAL_DIRTY_REASON_BY_ACTION.get(action, f"manual_dirty:{action}")
    event: dict[str, object] = {"action": action}
    if module is not None:
        event["module_id"] = str(module.id)
        if getattr(module, "canonical_module_id", None):
            event["canonical_module_id"] = module.canonical_module_id
    if fields:
        event["fields"] = list(fields)
    if version_number is not None:
        event["version_number"] = version_number
    _mark_material_projection_dirty(material, reason, event=event)


def _material_image_asset_content_path(
    material_id: uuid.UUID,
    document_image_asset_id: str,
) -> str:
    return (
        f"/api/v1/materials/{material_id}/image-assets/"
        f"{document_image_asset_id}/content"
    )
