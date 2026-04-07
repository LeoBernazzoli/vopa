"""Tests for the module versioning service."""

import uuid

import pytest
from sqlalchemy import select

from backend.models.material import MaterialModule, ModuleVersion
from backend.services.versioning import (
    MAX_VERSIONS,
    create_version,
    get_version,
    get_versions,
    prune_versions,
    restore_version,
)


class TestCreateVersion:
    async def test_create_first_version(self, db, test_material):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            content_md="Original",
        )
        db.add(module)
        await db.commit()
        await db.refresh(module)

        version = await create_version(db, module.id, source="ai")
        await db.commit()

        assert version.version_number == 1
        assert version.source == "ai"
        assert version.content_md == "Original"

    async def test_version_numbers_increment(self, db, test_material):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            content_md="Content",
        )
        db.add(module)
        await db.commit()
        await db.refresh(module)

        v1 = await create_version(db, module.id, source="ai")
        v2 = await create_version(db, module.id, source="user")
        await db.commit()

        assert v1.version_number == 1
        assert v2.version_number == 2

    async def test_create_version_with_explicit_content(self, db, test_material):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
        )
        db.add(module)
        await db.commit()
        await db.refresh(module)

        version = await create_version(
            db, module.id, source="ai",
            content_md="Explicit content",
            notes_md="Explicit notes",
            speaker_notes_md="Explicit speaker notes",
        )
        await db.commit()

        assert version.content_md == "Explicit content"
        assert version.notes_md == "Explicit notes"
        assert version.speaker_notes_md == "Explicit speaker notes"


class TestGetVersions:
    async def test_list_versions_newest_first(self, db, test_material):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            content_md="Content",
        )
        db.add(module)
        await db.commit()
        await db.refresh(module)

        await create_version(db, module.id, source="ai")
        await create_version(db, module.id, source="user")
        await create_version(db, module.id, source="ai_regenerate")
        await db.commit()

        versions = await get_versions(db, module.id)
        assert len(versions) == 3
        assert versions[0].version_number == 3  # newest first
        assert versions[2].version_number == 1

    async def test_get_specific_version(self, db, test_material):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            content_md="Content",
        )
        db.add(module)
        await db.commit()
        await db.refresh(module)

        await create_version(db, module.id, source="ai")
        await db.commit()

        version = await get_version(db, module.id, 1)
        assert version.version_number == 1
        assert version.source == "ai"

    async def test_get_nonexistent_version_raises_404(self, db, test_material):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
        )
        db.add(module)
        await db.commit()
        await db.refresh(module)

        from fastapi import HTTPException
        with pytest.raises(HTTPException) as exc_info:
            await get_version(db, module.id, 999)
        assert exc_info.value.status_code == 404


class TestRestoreVersion:
    async def test_restore_creates_new_version(self, db, test_material):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            content_md="V1 content",
            speaker_notes_md="Speaker V1",
        )
        db.add(module)
        await db.commit()
        await db.refresh(module)

        # Create version 1
        await create_version(db, module.id, source="ai")
        # Modify module
        module.content_md = "V2 content"
        module.speaker_notes_md = "Speaker V2"
        await db.commit()
        # Create version 2
        await create_version(db, module.id, source="user")
        await db.commit()

        # Restore version 1
        restored = await restore_version(db, module.id, 1)
        await db.commit()

        assert restored.version_number == 3
        assert restored.source == "restore"
        assert restored.restored_from == 1
        assert restored.content_md == "V1 content"

        # Module content should also be updated
        await db.refresh(module)
        assert module.content_md == "V1 content"
        assert module.speaker_notes_md == "Speaker V1"


class TestPruneVersions:
    async def test_no_prune_under_limit(self, db, test_material):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            content_md="Content",
        )
        db.add(module)
        await db.commit()
        await db.refresh(module)

        for _ in range(10):
            await create_version(db, module.id, source="user")
        await db.commit()

        deleted = await prune_versions(db, module.id)
        assert deleted == 0

    async def test_prune_deletes_user_versions_first(self, db, test_material):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            content_md="Content",
        )
        db.add(module)
        await db.commit()
        await db.refresh(module)

        # Create MAX_VERSIONS user versions + 2 AI versions
        for i in range(MAX_VERSIONS):
            v = ModuleVersion(
                module_id=module.id,
                version_number=i + 1,
                source="user",
                content_md=f"v{i + 1}",
            )
            db.add(v)
        await db.flush()

        # Add 2 more (exceeding limit)
        for i in range(2):
            v = ModuleVersion(
                module_id=module.id,
                version_number=MAX_VERSIONS + i + 1,
                source="ai",
                content_md=f"ai_v{i + 1}",
            )
            db.add(v)
        await db.flush()

        deleted = await prune_versions(db, module.id)
        assert deleted == 2  # oldest 2 user versions deleted

        # AI versions should still be present
        stmt = (
            select(ModuleVersion)
            .where(
                ModuleVersion.module_id == module.id,
                ModuleVersion.source == "ai",
            )
        )
        result = await db.execute(stmt)
        ai_versions = result.scalars().all()
        assert len(ai_versions) == 2
