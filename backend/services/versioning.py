"""Module versioning service for undo/restore functionality."""

import uuid

from fastapi import HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.material import MaterialModule, ModuleVersion

# AI-generated sources are protected from pruning
_AI_SOURCES = frozenset({"ai", "ai_regenerate"})
MAX_VERSIONS = 50


async def _next_version_number(db: AsyncSession, module_id: uuid.UUID) -> int:
    """Return the next version number for a module (max + 1)."""
    stmt = (
        select(func.coalesce(func.max(ModuleVersion.version_number), 0))
        .where(ModuleVersion.module_id == module_id)
    )
    result = await db.execute(stmt)
    return result.scalar_one() + 1


async def create_version(
    db: AsyncSession,
    module_id: uuid.UUID,
    source: str,
    *,
    content_md: str | None = None,
    content_html: str | None = None,
    content_json: dict | None = None,
    notes_md: str | None = None,
    speaker_notes_md: str | None = None,
    assessment: dict | None = None,
    instructions: str | None = None,
    restored_from: int | None = None,
) -> ModuleVersion:
    """Snapshot current module content as a new version.

    If content_md/notes_md/assessment are not provided, they are read from
    the module itself (typical for user edits and AI generations).
    """
    if content_md is None and notes_md is None and speaker_notes_md is None and assessment is None:
        stmt = select(MaterialModule).where(MaterialModule.id == module_id)
        result = await db.execute(stmt)
        module = result.scalar_one_or_none()
        if module is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Module not found",
            )
        content_md = module.content_md
        content_html = content_html or module.content_html
        content_json = content_json or module.content_json
        notes_md = module.notes_md
        speaker_notes_md = module.speaker_notes_md
        assessment = module.assessment

    version_number = await _next_version_number(db, module_id)

    version = ModuleVersion(
        module_id=module_id,
        version_number=version_number,
        source=source,
        content_md=content_md,
        content_html=content_html,
        content_json=content_json,
        notes_md=notes_md,
        speaker_notes_md=speaker_notes_md,
        assessment=assessment,
        instructions=instructions,
        restored_from=restored_from,
    )
    db.add(version)
    await db.flush()

    # Prune if over limit
    await prune_versions(db, module_id)

    return version


async def get_versions(
    db: AsyncSession, module_id: uuid.UUID
) -> list[ModuleVersion]:
    """List all versions for a module, newest first."""
    stmt = (
        select(ModuleVersion)
        .where(ModuleVersion.module_id == module_id)
        .order_by(ModuleVersion.version_number.desc())
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def get_version(
    db: AsyncSession, module_id: uuid.UUID, version_number: int
) -> ModuleVersion:
    """Get a specific version by module_id + version_number."""
    stmt = select(ModuleVersion).where(
        ModuleVersion.module_id == module_id,
        ModuleVersion.version_number == version_number,
    )
    result = await db.execute(stmt)
    version = result.scalar_one_or_none()
    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Version not found",
        )
    return version


async def restore_version(
    db: AsyncSession,
    module_id: uuid.UUID,
    version_number: int,
) -> ModuleVersion:
    """Restore a previous version by creating a NEW version with its content.

    Also updates the module's current content to match.
    """
    old_version = await get_version(db, module_id, version_number)

    # Create new version with restored content
    new_version = await create_version(
        db,
        module_id,
        source="restore",
        content_md=old_version.content_md,
        content_html=old_version.content_html,
        content_json=old_version.content_json,
        notes_md=old_version.notes_md,
        speaker_notes_md=old_version.speaker_notes_md,
        assessment=old_version.assessment,
        restored_from=version_number,
    )

    # Update the module's current content
    stmt = select(MaterialModule).where(MaterialModule.id == module_id)
    result = await db.execute(stmt)
    module = result.scalar_one()
    module.content_md = old_version.content_md
    module.content_html = old_version.content_html
    module.content_json = old_version.content_json
    module.notes_md = old_version.notes_md
    module.speaker_notes_md = old_version.speaker_notes_md
    module.assessment = old_version.assessment

    return new_version


async def prune_versions(db: AsyncSession, module_id: uuid.UUID) -> int:
    """If a module has >MAX_VERSIONS versions, delete oldest USER versions first.

    AI versions (source in {ai, ai_regenerate}) are NEVER deleted.
    Returns the number of versions deleted.
    """
    # Count total versions
    count_stmt = (
        select(func.count())
        .select_from(ModuleVersion)
        .where(ModuleVersion.module_id == module_id)
    )
    result = await db.execute(count_stmt)
    total = result.scalar_one()

    if total <= MAX_VERSIONS:
        return 0

    excess = total - MAX_VERSIONS

    # Find the oldest user/restore versions to delete
    deletable_stmt = (
        select(ModuleVersion.id)
        .where(
            ModuleVersion.module_id == module_id,
            ModuleVersion.source.notin_(list(_AI_SOURCES)),
        )
        .order_by(ModuleVersion.version_number.asc())
        .limit(excess)
    )
    result = await db.execute(deletable_stmt)
    ids_to_delete = list(result.scalars().all())

    if ids_to_delete:
        await db.execute(
            delete(ModuleVersion).where(ModuleVersion.id.in_(ids_to_delete))
        )

    return len(ids_to_delete)
