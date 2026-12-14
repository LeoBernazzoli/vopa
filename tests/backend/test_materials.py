"""Tests for material CRUD, modules, and structure endpoints."""

import uuid

from sqlalchemy import select

from backend.models.material import MaterialCanonicalState, MaterialModule, ModuleVersion
from backend.services.versioning import create_version as svc_create_version


class TestGetMaterial:
    async def test_get_existing(self, client, test_material):
        resp = await client.get(f"/api/v1/materials/{test_material.id}")
        assert resp.status_code == 200
        body = resp.json()
        assert body["title"] == "Test Course"
        assert body["material_type"] == "course"
        assert body["status"] == "pending"

    async def test_get_nonexistent(self, client):
        resp = await client.get(f"/api/v1/materials/{uuid.uuid4()}")
        assert resp.status_code == 404

    async def test_get_canonical_state(self, client, db, test_material):
        state = MaterialCanonicalState(
            material_id=test_material.id,
            ckb_id="project_test",
            course_config_json={"title": "Canonical course"},
            blueprint_json={"id": "bp_001"},
            package_json={"id": "pkg_001"},
            package_id="pkg_001",
            blueprint_id="bp_001",
            review_state={"state": "draft"},
        )
        db.add(state)
        test_material.ckb_id = "project_test"
        test_material.package_id = "pkg_001"
        test_material.blueprint_id = "bp_001"
        await db.commit()

        resp = await client.get(f"/api/v1/materials/{test_material.id}/canonical-state")
        assert resp.status_code == 200
        body = resp.json()
        assert body["package_id"] == "pkg_001"
        assert body["ckb_id"] == "project_test"

    async def test_apply_course_edit_endpoint(self, client, db, test_material, monkeypatch):
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {"canonical_projection_dirty": False}
        await db.commit()

        async def fake_apply_course_edit(*, db, material_id, operation_type, params, reason, actor):
            return {
                "operation": operation_type,
                "params": params,
                "package_id": "pkg_001",
                "canonical_state_version": 2,
                "generation_engine": "v15_generation_service_bridge",
                "review_state": {"state": "draft"},
            }

        monkeypatch.setattr(
            "backend.services.material_generation_runtime.apply_material_course_edit",
            fake_apply_course_edit,
        )

        resp = await client.post(
            f"/api/v1/materials/{test_material.id}/course-edit",
            json={
                "operation_type": "rename_module",
                "params": {"module_idx": 0, "new_title": "Nuovo"},
                "reason": "Rename",
            },
        )
        assert resp.status_code == 200
        assert resp.json()["operation"] == "rename_module"


class TestUpdateMaterial:
    async def test_update_title(self, client, test_material):
        resp = await client.put(
            f"/api/v1/materials/{test_material.id}",
            json={"title": "Updated Course Title"},
        )
        assert resp.status_code == 200
        assert resp.json()["title"] == "Updated Course Title"


class TestDeleteMaterial:
    async def test_delete_existing(self, client, test_material):
        resp = await client.delete(f"/api/v1/materials/{test_material.id}")
        assert resp.status_code == 204


class TestModules:
    async def test_list_modules_empty(self, client, test_material):
        resp = await client.get(f"/api/v1/materials/{test_material.id}/modules")
        assert resp.status_code == 200
        assert resp.json() == []

    async def test_create_module(self, client, test_material):
        resp = await client.post(
            f"/api/v1/materials/{test_material.id}/modules",
            json={"title": "Introduction", "content_md": "# Intro"},
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["title"] == "Introduction"
        assert body["content_md"] == "# Intro"
        assert body["order_index"] == 0
        assert body["is_manually_edited"] is True

    async def test_create_module_marks_canonical_material_dirty(self, client, db, test_material):
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {"canonical_projection_dirty": False}
        await db.commit()

        resp = await client.post(
            f"/api/v1/materials/{test_material.id}/modules",
            json={"title": "Introduction", "content_md": "# Intro"},
        )

        assert resp.status_code == 201
        await db.refresh(test_material)
        assert test_material.generation_stats["canonical_projection_dirty"] is True
        assert (
            "manual_dirty:create_module_not_representable_in_v15"
            in test_material.generation_stats["canonical_projection_dirty_reasons"]
        )

    async def test_get_module(self, client, db, test_material):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            content_md="Content",
        )
        db.add(module)
        await db.commit()
        await db.refresh(module)

        resp = await client.get(f"/api/v1/materials/{test_material.id}/modules/{module.id}")
        assert resp.status_code == 200
        assert resp.json()["title"] == "Module 1"

    async def test_split_module_endpoint_uses_canonical_edit(
        self,
        client,
        db,
        test_material,
        monkeypatch,
    ):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            canonical_module_id="mod_001",
        )
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {"canonical_projection_dirty": False}
        db.add(module)
        await db.commit()
        await db.refresh(module)

        captured = {}

        async def fake_apply_course_edit(*, db, material_id, operation_type, params, reason, actor):
            captured["material_id"] = material_id
            captured["operation_type"] = operation_type
            captured["params"] = params
            captured["reason"] = reason
            captured["actor"] = actor
            return {
                "operation": operation_type,
                "params": params,
                "package_id": "pkg_001",
                "canonical_state_version": 2,
                "generation_engine": "v15_generation_service_bridge",
                "review_state": {"state": "draft"},
            }

        monkeypatch.setattr(
            "backend.services.material_generation_runtime.apply_material_course_edit",
            fake_apply_course_edit,
        )

        resp = await client.post(
            f"/api/v1/materials/{test_material.id}/modules/{module.id}/split",
            json={"split_after_beat_idx": 0, "reason": "Spezza il modulo"},
        )
        assert resp.status_code == 200
        assert resp.json()["operation"] == "split_module"
        assert captured["operation_type"] == "split_module"
        assert captured["params"]["module_id"] == str(module.id)
        assert captured["params"]["split_after_beat_idx"] == 0
        assert captured["reason"] == "Spezza il modulo"

    async def test_rename_module_endpoint_uses_canonical_edit(
        self,
        client,
        db,
        test_material,
        monkeypatch,
    ):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            canonical_module_id="mod_001",
        )
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {"canonical_projection_dirty": False}
        db.add(module)
        await db.commit()
        await db.refresh(module)

        captured = {}

        async def fake_apply_course_edit(*, db, material_id, operation_type, params, reason, actor):
            captured["material_id"] = material_id
            captured["operation_type"] = operation_type
            captured["params"] = params
            captured["reason"] = reason
            captured["actor"] = actor
            return {
                "operation": operation_type,
                "params": params,
                "package_id": "pkg_001",
                "canonical_state_version": 2,
                "generation_engine": "v15_generation_service_bridge",
                "review_state": {"state": "draft"},
            }

        monkeypatch.setattr(
            "backend.services.material_generation_runtime.apply_material_course_edit",
            fake_apply_course_edit,
        )

        resp = await client.put(
            f"/api/v1/materials/{test_material.id}/modules/{module.id}/title",
            json={"title": "Module 1 Renamed", "reason": "Rinomina modulo"},
        )
        assert resp.status_code == 200
        assert resp.json()["operation"] == "rename_module"
        assert captured["operation_type"] == "rename_module"
        assert captured["params"]["module_id"] == str(module.id)
        assert captured["params"]["new_title"] == "Module 1 Renamed"
        assert captured["reason"] == "Rinomina modulo"

    async def test_merge_modules_endpoint_uses_canonical_edit(
        self,
        client,
        db,
        test_material,
        monkeypatch,
    ):
        module_a = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            canonical_module_id="mod_001",
        )
        module_b = MaterialModule(
            material_id=test_material.id,
            order_index=1,
            title="Module 2",
            canonical_module_id="mod_002",
        )
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {"canonical_projection_dirty": False}
        db.add_all([module_a, module_b])
        await db.commit()
        await db.refresh(module_a)
        await db.refresh(module_b)

        captured = {}

        async def fake_apply_course_edit(*, db, material_id, operation_type, params, reason, actor):
            captured["material_id"] = material_id
            captured["operation_type"] = operation_type
            captured["params"] = params
            captured["reason"] = reason
            captured["actor"] = actor
            return {
                "operation": operation_type,
                "params": params,
                "package_id": "pkg_001",
                "canonical_state_version": 2,
                "generation_engine": "v15_generation_service_bridge",
                "review_state": {"state": "draft"},
            }

        monkeypatch.setattr(
            "backend.services.material_generation_runtime.apply_material_course_edit",
            fake_apply_course_edit,
        )

        resp = await client.post(
            f"/api/v1/materials/{test_material.id}/modules/merge",
            json={
                "module_ids": [str(module_a.id), str(module_b.id)],
                "reason": "Unisci i moduli",
            },
        )
        assert resp.status_code == 200
        assert resp.json()["operation"] == "merge_modules"
        assert captured["operation_type"] == "merge_modules"
        assert captured["params"]["module_ids"] == [str(module_a.id), str(module_b.id)]
        assert captured["reason"] == "Unisci i moduli"

    async def test_set_module_bloom_target_endpoint_uses_canonical_edit(
        self,
        client,
        db,
        test_material,
        monkeypatch,
    ):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            canonical_module_id="mod_001",
        )
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {"canonical_projection_dirty": False}
        db.add(module)
        await db.commit()
        await db.refresh(module)

        captured = {}

        async def fake_apply_course_edit(*, db, material_id, operation_type, params, reason, actor):
            captured["material_id"] = material_id
            captured["operation_type"] = operation_type
            captured["params"] = params
            captured["reason"] = reason
            captured["actor"] = actor
            return {
                "operation": operation_type,
                "params": params,
                "package_id": "pkg_001",
                "canonical_state_version": 2,
                "generation_engine": "v15_generation_service_bridge",
                "review_state": {"state": "draft"},
            }

        monkeypatch.setattr(
            "backend.services.material_generation_runtime.apply_material_course_edit",
            fake_apply_course_edit,
        )

        resp = await client.put(
            f"/api/v1/materials/{test_material.id}/modules/{module.id}/bloom-target",
            json={"bloom_level": "analyze", "reason": "Alza il Bloom"},
        )
        assert resp.status_code == 200
        assert resp.json()["operation"] == "set_module_bloom_target"
        assert captured["operation_type"] == "set_module_bloom_target"
        assert captured["params"]["module_id"] == str(module.id)
        assert captured["params"]["bloom_level"] == "analyze"
        assert captured["reason"] == "Alza il Bloom"

    async def test_get_beat_image_candidates_endpoint_returns_canonical_payload(
        self,
        client,
        db,
        test_material,
        monkeypatch,
    ):
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {"canonical_projection_dirty": False}
        await db.commit()

        async def fake_get_candidates(*, db, material_id, beat_id):
            assert material_id == test_material.id
            assert beat_id == "beat_1"
            return {
                "module_idx": 0,
                "module_id": "mod_intro",
                "beat": {
                    "id": "beat_1",
                    "type": "teach",
                    "topic": "DPI essenziali",
                    "visual_asset_state": "auto_eligible",
                    "current_document_image_asset_id": None,
                },
                "candidates": [
                    {
                        "document_image_asset_id": "img_001",
                        "image_id": "raw_001",
                        "source_document_id": "doc_001",
                        "page": 2,
                        "caption": "Schema DPI",
                        "alt_text": "Schema DPI",
                        "analysis_confidence": 0.91,
                        "source_heading": "DPI",
                        "selected": False,
                    }
                ],
                "visual_asset_warnings": [
                    {
                        "type": "manual_state_dropped",
                        "module_id": "mod_intro",
                        "old_beat_id": "beat_old",
                        "reason": "beat_identity_changed",
                        "dropped_asset_document_image_asset_id": "img_old",
                    }
                ],
            }

        monkeypatch.setattr(
            "backend.services.material_generation_runtime.get_material_beat_image_candidates",
            fake_get_candidates,
        )

        resp = await client.get(
            f"/api/v1/materials/{test_material.id}/beats/beat_1/image-candidates"
        )

        assert resp.status_code == 200
        body = resp.json()
        assert body["beat"]["id"] == "beat_1"
        assert body["candidates"][0]["document_image_asset_id"] == "img_001"
        assert body["candidates"][0]["content_url"].endswith("/img_001/content")
        assert (
            body["visual_asset_warnings"][0]["dropped_asset_document_image_asset_id"] == "img_old"
        )

    async def test_replace_beat_visual_asset_endpoint_uses_canonical_edit(
        self,
        client,
        db,
        test_material,
        monkeypatch,
    ):
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {"canonical_projection_dirty": False}
        await db.commit()

        captured = {}

        async def fake_apply_course_edit(*, db, material_id, operation_type, params, reason, actor):
            captured["material_id"] = material_id
            captured["operation_type"] = operation_type
            captured["params"] = params
            captured["reason"] = reason
            captured["actor"] = actor
            return {
                "operation": operation_type,
                "params": params,
                "package_id": "pkg_001",
                "canonical_state_version": 3,
                "generation_engine": "v15_generation_service_bridge",
                "review_state": {"state": "draft"},
            }

        monkeypatch.setattr(
            "backend.services.material_generation_runtime.apply_material_course_edit",
            fake_apply_course_edit,
        )

        asset_id = uuid.uuid4()
        resp = await client.put(
            f"/api/v1/materials/{test_material.id}/beats/beat_1/visual-asset",
            json={
                "document_image_asset_id": str(asset_id),
                "caption": "Schema DPI",
                "alt_text": "Schema DPI",
                "reason": "Sostituisci immagine",
            },
        )

        assert resp.status_code == 200
        assert captured["operation_type"] == "replace_beat_visual_asset"
        assert captured["params"]["beat_id"] == "beat_1"
        assert captured["params"]["document_image_asset_id"] == str(asset_id)
        assert captured["reason"] == "Sostituisci immagine"

    async def test_suppress_beat_visual_asset_endpoint_uses_canonical_edit(
        self,
        client,
        db,
        test_material,
        monkeypatch,
    ):
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {"canonical_projection_dirty": False}
        await db.commit()

        captured = {}

        async def fake_apply_course_edit(*, db, material_id, operation_type, params, reason, actor):
            captured["operation_type"] = operation_type
            captured["params"] = params
            captured["reason"] = reason
            return {
                "operation": operation_type,
                "params": params,
                "package_id": "pkg_001",
                "canonical_state_version": 3,
                "generation_engine": "v15_generation_service_bridge",
                "review_state": {"state": "draft"},
            }

        monkeypatch.setattr(
            "backend.services.material_generation_runtime.apply_material_course_edit",
            fake_apply_course_edit,
        )

        resp = await client.delete(
            f"/api/v1/materials/{test_material.id}/beats/beat_1/visual-asset"
        )

        assert resp.status_code == 200
        assert captured["operation_type"] == "suppress_beat_visual_asset"
        assert captured["params"] == {"beat_id": "beat_1"}
        assert captured["reason"] == "Beat visual asset suppressed via editor"

    async def test_enable_auto_beat_visual_asset_endpoint_uses_canonical_edit(
        self,
        client,
        db,
        test_material,
        monkeypatch,
    ):
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {"canonical_projection_dirty": False}
        await db.commit()

        captured = {}

        async def fake_apply_course_edit(*, db, material_id, operation_type, params, reason, actor):
            captured["operation_type"] = operation_type
            captured["params"] = params
            captured["reason"] = reason
            return {
                "operation": operation_type,
                "params": params,
                "package_id": "pkg_001",
                "canonical_state_version": 3,
                "generation_engine": "v15_generation_service_bridge",
                "review_state": {"state": "draft"},
            }

        monkeypatch.setattr(
            "backend.services.material_generation_runtime.apply_material_course_edit",
            fake_apply_course_edit,
        )

        resp = await client.post(
            f"/api/v1/materials/{test_material.id}/beats/beat_1/visual-asset/auto"
        )

        assert resp.status_code == 200
        assert captured["operation_type"] == "enable_auto_beat_visual_asset"
        assert captured["params"] == {"beat_id": "beat_1"}
        assert captured["reason"] == "Beat visual asset auto-selection re-enabled via editor"

    async def test_replace_module_notes_endpoint_uses_overlay_runtime(
        self,
        client,
        db,
        test_material,
        monkeypatch,
    ):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            canonical_module_id="mod_001",
        )
        db.add(module)
        await db.commit()
        await db.refresh(module)

        captured = {}

        async def fake_replace_notes(
            *,
            db,
            material_id,
            module_id,
            notes_md,
            reason,
            actor,
            version_source="user",
            snapshot_before_apply=True,
        ):
            captured["material_id"] = material_id
            captured["module_id"] = module_id
            captured["notes_md"] = notes_md
            captured["reason"] = reason
            captured["actor"] = actor
            return {
                "module_id": str(module.id),
                "material_id": str(test_material.id),
                "canonical_module_id": "mod_001",
                "title": module.title,
                "base_content_json": {"version": 1, "blocks": []},
                "base_notes_md": "Base notes",
                "base_speaker_notes_md": None,
                "overlay_ops_json": [{"op": "replace_notes_md", "notes_md": notes_md}],
                "resolved_content_json": {"version": 1, "blocks": []},
                "resolved_content_html": "",
                "resolved_content_md": "",
                "resolved_notes_md": notes_md,
                "resolved_speaker_notes_md": None,
                "projection_version": 2,
                "has_overlays": True,
                "is_manually_edited": True,
            }

        monkeypatch.setattr(
            "backend.services.editor_runtime.replace_module_projection_notes",
            fake_replace_notes,
        )

        resp = await client.put(
            f"/api/v1/materials/{test_material.id}/modules/{module.id}/notes",
            json={"notes_md": "Note editor", "reason": "Aggiorna note"},
        )
        assert resp.status_code == 200
        assert resp.json()["resolved_notes_md"] == "Note editor"
        assert captured["notes_md"] == "Note editor"

    async def test_replace_module_speaker_notes_endpoint_uses_overlay_runtime(
        self,
        client,
        db,
        test_material,
        monkeypatch,
    ):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            canonical_module_id="mod_001",
        )
        db.add(module)
        await db.commit()
        await db.refresh(module)

        captured = {}

        async def fake_replace_speaker_notes(
            *,
            db,
            material_id,
            module_id,
            speaker_notes_md,
            reason,
            actor,
            version_source="user",
            snapshot_before_apply=True,
        ):
            captured["material_id"] = material_id
            captured["module_id"] = module_id
            captured["speaker_notes_md"] = speaker_notes_md
            captured["reason"] = reason
            captured["actor"] = actor
            return {
                "module_id": str(module.id),
                "material_id": str(test_material.id),
                "canonical_module_id": "mod_001",
                "title": module.title,
                "base_content_json": {"version": 1, "blocks": []},
                "base_notes_md": None,
                "base_speaker_notes_md": None,
                "overlay_ops_json": [
                    {"op": "replace_speaker_notes", "speaker_notes_md": speaker_notes_md}
                ],
                "resolved_content_json": {"version": 1, "blocks": []},
                "resolved_content_html": "",
                "resolved_content_md": "",
                "resolved_notes_md": None,
                "resolved_speaker_notes_md": speaker_notes_md,
                "projection_version": 2,
                "has_overlays": True,
                "is_manually_edited": True,
            }

        monkeypatch.setattr(
            "backend.services.editor_runtime.replace_module_projection_speaker_notes",
            fake_replace_speaker_notes,
        )

        resp = await client.put(
            f"/api/v1/materials/{test_material.id}/modules/{module.id}/speaker-notes",
            json={"speaker_notes_md": "Speaker cues", "reason": "Aggiorna speaker notes"},
        )
        assert resp.status_code == 200
        assert resp.json()["resolved_speaker_notes_md"] == "Speaker cues"
        assert captured["speaker_notes_md"] == "Speaker cues"

    async def test_get_module_projection(self, client, db, test_material, monkeypatch):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
        )
        db.add(module)
        await db.commit()
        await db.refresh(module)

        async def fake_projection(_db, _material_id, _module_id):
            return {
                "module_id": str(module.id),
                "material_id": str(test_material.id),
                "canonical_module_id": "mod_001",
                "title": "Module 1",
                "base_content_json": {"version": 1, "blocks": []},
                "base_notes_md": None,
                "base_speaker_notes_md": None,
                "overlay_ops_json": [],
                "resolved_content_json": {"version": 1, "blocks": []},
                "resolved_content_html": "",
                "resolved_content_md": "",
                "resolved_notes_md": None,
                "resolved_speaker_notes_md": None,
                "projection_version": 1,
                "has_overlays": False,
                "is_manually_edited": False,
            }

        monkeypatch.setattr(
            "backend.services.editor_runtime.get_module_projection",
            fake_projection,
        )

        resp = await client.get(
            f"/api/v1/materials/{test_material.id}/modules/{module.id}/projection"
        )
        assert resp.status_code == 200
        assert resp.json()["projection_version"] == 1

    async def test_update_module_manual_path_creates_version_for_legacy_material(
        self, client, db, test_material
    ):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            content_md="Original content",
        )
        db.add(module)
        await db.commit()
        await db.refresh(module)

        resp = await client.put(
            f"/api/v1/materials/{test_material.id}/modules/{module.id}",
            json={"content_md": "Updated content"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["content_md"] == "Updated content"
        assert body["is_manually_edited"] is True
        versions = await db.execute(
            select(ModuleVersion).where(ModuleVersion.module_id == module.id)
        )
        assert len(list(versions.scalars().all())) == 1

    async def test_update_module_canonical_missing_linkage_blocks(self, client, db, test_material):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            content_md="Original content",
        )
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {"canonical_projection_dirty": False}
        db.add(module)
        await db.commit()
        await db.refresh(module)

        resp = await client.put(
            f"/api/v1/materials/{test_material.id}/modules/{module.id}",
            json={"content_md": "Updated content"},
        )

        assert resp.status_code == 409
        assert "missing canonical package linkage" in resp.json()["detail"]

    async def test_update_module_content_uses_overlay_runtime_when_available(
        self,
        client,
        db,
        test_material,
        monkeypatch,
    ):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            canonical_module_id="mod_001",
            content_md="Original content",
        )
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {"canonical_projection_dirty": False}
        db.add(module)
        await db.commit()
        await db.refresh(module)

        captured = {}

        async def fake_replace_projection(
            *,
            db,
            material_id,
            module_id,
            content_json,
            content_html,
            content_md,
            reason,
            actor,
            version_source="user",
            snapshot_before_apply=True,
        ):
            captured["material_id"] = material_id
            captured["module_id"] = module_id
            captured["content_md"] = content_md
            module.content_md = content_md
            await db.commit()
            return {"module_id": str(module.id)}

        monkeypatch.setattr(
            "backend.services.editor_runtime.replace_module_projection_content",
            fake_replace_projection,
        )

        resp = await client.put(
            f"/api/v1/materials/{test_material.id}/modules/{module.id}",
            json={"content_md": "Updated through overlay"},
        )
        assert resp.status_code == 200
        assert resp.json()["content_md"] == "Updated through overlay"
        assert captured["content_md"] == "Updated through overlay"
        await db.refresh(test_material)
        assert test_material.generation_stats["canonical_projection_dirty"] is False

    async def test_update_module_notes_uses_overlay_runtime_when_available(
        self,
        client,
        db,
        test_material,
        monkeypatch,
    ):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            canonical_module_id="mod_001",
            notes_md="Original notes",
        )
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {"canonical_projection_dirty": False}
        db.add(module)
        await db.commit()
        await db.refresh(module)

        captured = {}

        async def fake_replace_notes(
            *,
            db,
            material_id,
            module_id,
            notes_md,
            reason,
            actor,
            version_source="user",
            snapshot_before_apply=True,
        ):
            captured["material_id"] = material_id
            captured["module_id"] = module_id
            captured["notes_md"] = notes_md
            module.notes_md = notes_md
            await db.commit()
            return {"module_id": str(module.id)}

        monkeypatch.setattr(
            "backend.services.editor_runtime.replace_module_projection_notes",
            fake_replace_notes,
        )

        resp = await client.put(
            f"/api/v1/materials/{test_material.id}/modules/{module.id}",
            json={"notes_md": "Updated notes"},
        )
        assert resp.status_code == 200
        assert resp.json()["notes_md"] == "Updated notes"
        assert captured["notes_md"] == "Updated notes"
        await db.refresh(test_material)
        assert test_material.generation_stats["canonical_projection_dirty"] is False

    async def test_update_module_title_uses_canonical_rename_when_available(
        self,
        client,
        db,
        test_material,
        monkeypatch,
    ):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            canonical_module_id="mod_001",
            content_md="Original content",
        )
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {"canonical_projection_dirty": False}
        db.add(module)
        await db.commit()
        await db.refresh(module)

        captured = {}

        async def fake_apply_course_edit(*, db, material_id, operation_type, params, reason, actor):
            captured["material_id"] = material_id
            captured["operation_type"] = operation_type
            captured["params"] = params
            captured["reason"] = reason
            captured["actor"] = actor
            module.title = params["new_title"]
            test_material.generation_stats = {"canonical_projection_dirty": False}
            await db.commit()
            return {"operation": operation_type}

        monkeypatch.setattr(
            "backend.services.material_generation_runtime.apply_material_course_edit",
            fake_apply_course_edit,
        )

        resp = await client.put(
            f"/api/v1/materials/{test_material.id}/modules/{module.id}",
            json={"title": "Module 1 Renamed"},
        )
        assert resp.status_code == 200
        assert resp.json()["title"] == "Module 1 Renamed"
        assert captured["operation_type"] == "rename_module"
        assert captured["params"]["module_id"] == str(module.id)
        assert captured["params"]["new_title"] == "Module 1 Renamed"
        await db.refresh(test_material)
        assert test_material.generation_stats["canonical_projection_dirty"] is False

    async def test_update_module_title_and_content_uses_semantic_plus_overlay_paths(
        self,
        client,
        db,
        test_material,
        monkeypatch,
    ):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            canonical_module_id="mod_001",
            content_md="Original content",
        )
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {"canonical_projection_dirty": False}
        db.add(module)
        await db.commit()
        await db.refresh(module)

        calls = []

        async def fake_apply_course_edit(*, db, material_id, operation_type, params, reason, actor):
            calls.append(("semantic", operation_type, params["new_title"]))
            module.title = params["new_title"]
            await db.commit()
            return {"operation": operation_type}

        async def fake_replace_projection(
            *,
            db,
            material_id,
            module_id,
            content_json,
            content_html,
            content_md,
            reason,
            actor,
            version_source="user",
            snapshot_before_apply=True,
        ):
            calls.append(("overlay", content_md))
            module.content_md = content_md
            await db.commit()
            return {"module_id": str(module.id)}

        monkeypatch.setattr(
            "backend.services.material_generation_runtime.apply_material_course_edit",
            fake_apply_course_edit,
        )
        monkeypatch.setattr(
            "backend.services.editor_runtime.replace_module_projection_content",
            fake_replace_projection,
        )

        resp = await client.put(
            f"/api/v1/materials/{test_material.id}/modules/{module.id}",
            json={"title": "Module 1 Renamed", "content_md": "Overlay content"},
        )
        assert resp.status_code == 200
        assert resp.json()["title"] == "Module 1 Renamed"
        assert resp.json()["content_md"] == "Overlay content"
        assert calls == [
            ("semantic", "rename_module", "Module 1 Renamed"),
            ("overlay", "Overlay content"),
        ]

    async def test_update_module_routes_supported_fields_canonically_and_marks_assessment_manual_dirty(
        self,
        client,
        db,
        test_material,
        monkeypatch,
    ):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            canonical_module_id="mod_001",
            assessment={"questions": [{"id": "q-current"}]},
        )
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {"canonical_projection_dirty": False}
        db.add(module)
        await db.commit()
        await db.refresh(module)

        calls = []

        async def fake_apply_course_edit(*, db, material_id, operation_type, params, reason, actor):
            calls.append(("semantic", operation_type, params["new_title"]))
            module.title = params["new_title"]
            await db.commit()
            return {"operation": operation_type}

        monkeypatch.setattr(
            "backend.services.material_generation_runtime.apply_material_course_edit",
            fake_apply_course_edit,
        )

        resp = await client.put(
            f"/api/v1/materials/{test_material.id}/modules/{module.id}",
            json={
                "title": "Module 1 Renamed",
                "assessment": {"questions": [{"id": "q-restored"}]},
            },
        )

        assert resp.status_code == 200
        assert resp.json()["title"] == "Module 1 Renamed"
        assert resp.json()["assessment"] == {"questions": [{"id": "q-restored"}]}
        assert calls == [("semantic", "rename_module", "Module 1 Renamed")]
        await db.refresh(module)
        await db.refresh(test_material)
        assert module.is_manually_edited is True
        assert test_material.generation_stats["canonical_projection_dirty"] is True
        assert (
            "manual_dirty:update_module_fields_not_representable_in_v15"
            in test_material.generation_stats["canonical_projection_dirty_reasons"]
        )
        assert test_material.generation_stats["canonical_projection_dirty_events"][-1][
            "fields"
        ] == ["assessment"]

    async def test_delete_module(self, client, db, test_material):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
        )
        db.add(module)
        await db.commit()
        await db.refresh(module)

        resp = await client.delete(f"/api/v1/materials/{test_material.id}/modules/{module.id}")
        assert resp.status_code == 204

    async def test_delete_module_reindexes_and_marks_canonical_material_dirty(
        self,
        client,
        db,
        test_material,
    ):
        module_a = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            canonical_module_id="mod_001",
        )
        module_b = MaterialModule(
            material_id=test_material.id,
            order_index=1,
            title="Module 2",
            canonical_module_id="mod_002",
        )
        test_material.package_id = "pkg_001"
        test_material.module_count = 2
        test_material.generation_stats = {"canonical_projection_dirty": False}
        db.add_all([module_a, module_b])
        await db.commit()
        await db.refresh(module_b)

        resp = await client.delete(f"/api/v1/materials/{test_material.id}/modules/{module_a.id}")

        assert resp.status_code == 204
        await db.refresh(module_b)
        await db.refresh(test_material)
        assert module_b.order_index == 0
        assert test_material.module_count == 1
        assert (
            "manual_dirty:delete_module_not_representable_in_v15"
            in test_material.generation_stats["canonical_projection_dirty_reasons"]
        )

    async def test_reorder_modules_noop_does_not_mark_material_dirty(
        self,
        client,
        db,
        test_material,
    ):
        module_a = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            canonical_module_id="mod_001",
        )
        module_b = MaterialModule(
            material_id=test_material.id,
            order_index=1,
            title="Module 2",
            canonical_module_id="mod_002",
        )
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {"canonical_projection_dirty": False}
        db.add_all([module_a, module_b])
        await db.commit()

        resp = await client.patch(
            f"/api/v1/materials/{test_material.id}/modules/reorder",
            json={"order": [str(module_a.id), str(module_b.id)]},
        )

        assert resp.status_code == 204
        await db.refresh(test_material)
        assert test_material.generation_stats["canonical_projection_dirty"] is False

    async def test_reorder_modules_marks_canonical_material_dirty(
        self,
        client,
        db,
        test_material,
    ):
        module_a = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            canonical_module_id="mod_001",
        )
        module_b = MaterialModule(
            material_id=test_material.id,
            order_index=1,
            title="Module 2",
            canonical_module_id="mod_002",
        )
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {"canonical_projection_dirty": False}
        db.add_all([module_a, module_b])
        await db.commit()

        resp = await client.patch(
            f"/api/v1/materials/{test_material.id}/modules/reorder",
            json={"order": [str(module_b.id), str(module_a.id)]},
        )

        assert resp.status_code == 204
        await db.refresh(module_a)
        await db.refresh(module_b)
        await db.refresh(test_material)
        assert module_b.order_index == 0
        assert module_a.order_index == 1
        assert (
            "manual_dirty:reorder_modules_not_representable_in_v15"
            in test_material.generation_stats["canonical_projection_dirty_reasons"]
        )

    async def test_regenerate_module_enqueues_typed_contract(
        self,
        client,
        db,
        test_material,
        monkeypatch,
    ):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            canonical_module_id="mod_001",
            content_md="Existing content",
        )
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {"canonical_projection_dirty": False}
        db.add(module)
        await db.commit()
        await db.refresh(module)

        captured = {}

        class FakeJob:
            job_id = "job-regenerate-001"

        class FakePool:
            async def enqueue_job(self, name, material_id, module_id, request):
                captured["name"] = name
                captured["material_id"] = material_id
                captured["module_id"] = module_id
                captured["request"] = request
                return FakeJob()

            async def aclose(self):
                return None

        async def fake_create_pool(*_args, **_kwargs):
            return FakePool()

        monkeypatch.setattr("arq.connections.create_pool", fake_create_pool)

        resp = await client.post(
            f"/api/v1/materials/{test_material.id}/modules/{module.id}/regenerate",
            json={
                "instructions": "Rendi piu pratici i beat 1 e 2",
                "regeneration_scope": "beats_subset",
                "target_beat_indices": [1, 2],
                "rewrite_mode": "simplify",
                "preserve": ["assessment"],
                "target_bloom_level": "apply",
                "retrieval_scope": "module_plus_neighbors",
                "reason": "Aggiorna la parte centrale",
            },
        )

        assert resp.status_code == 202
        assert resp.json()["job_id"] == "job-regenerate-001"
        assert resp.json()["regeneration_scope"] == "beats_subset"
        assert resp.json()["target_beat_indices"] == [1, 2]
        assert resp.json()["rewrite_mode"] == "simplify"
        assert resp.json()["preserve"] == ["assessment"]
        assert resp.json()["target_bloom_level"] == "apply"
        assert resp.json()["retrieval_scope"] == "module_plus_neighbors"
        assert captured["name"] == "regenerate_single_module"
        assert captured["material_id"] == str(test_material.id)
        assert captured["module_id"] == str(module.id)
        assert captured["request"] == {
            "instructions": "Rendi piu pratici i beat 1 e 2",
            "regeneration_scope": "beats_subset",
            "target_beat_indices": [1, 2],
            "rewrite_mode": "simplify",
            "preserve": ["assessment"],
            "target_bloom_level": "apply",
            "retrieval_scope": "module_plus_neighbors",
            "reason": "Aggiorna la parte centrale",
        }

    async def test_regenerate_module_blocks_when_canonical_projection_is_dirty(
        self,
        client,
        db,
        test_material,
    ):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            canonical_module_id="mod_001",
            content_md="Existing content",
        )
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {
            "canonical_projection_dirty": True,
            "canonical_projection_dirty_reasons": ["module_updated_manually"],
        }
        db.add(module)
        await db.commit()
        await db.refresh(module)

        resp = await client.post(
            f"/api/v1/materials/{test_material.id}/modules/{module.id}/regenerate",
            json={"instructions": "Aggiorna il taglio"},
        )
        assert resp.status_code == 409
        assert "diverged" in resp.json()["detail"]

    async def test_presentation_patch_endpoint(self, client, db, test_material, monkeypatch):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
        )
        db.add(module)
        await db.commit()
        await db.refresh(module)

        async def fake_presentation_patch(*, db, material_id, module_id, patch_ops, reason, actor):
            return {
                "module_id": str(module.id),
                "material_id": str(test_material.id),
                "canonical_module_id": "mod_001",
                "title": module.title,
                "base_content_json": {"version": 1, "blocks": []},
                "base_notes_md": None,
                "base_speaker_notes_md": None,
                "overlay_ops_json": patch_ops,
                "resolved_content_json": {"version": 1, "blocks": []},
                "resolved_content_html": "",
                "resolved_content_md": "",
                "resolved_notes_md": None,
                "resolved_speaker_notes_md": None,
                "projection_version": 2,
                "has_overlays": True,
                "is_manually_edited": True,
            }

        monkeypatch.setattr(
            "backend.services.editor_runtime.apply_presentation_patch",
            fake_presentation_patch,
        )

        resp = await client.post(
            f"/api/v1/materials/{test_material.id}/modules/{module.id}/presentation-patch",
            json={
                "patch_ops": [
                    {
                        "op": "append_block",
                        "block": {
                            "id": "b2",
                            "type": "paragraph",
                            "html": "Nuovo",
                            "outer_tag": "p",
                        },
                    }
                ],
                "reason": "Append block",
            },
        )
        assert resp.status_code == 200
        assert resp.json()["has_overlays"] is True
        assert resp.json()["projection_version"] == 2

    async def test_restore_module_version_uses_overlay_runtime_when_assessment_is_unchanged(
        self,
        client,
        db,
        test_material,
        monkeypatch,
    ):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            canonical_module_id="mod_001",
            assessment={"questions": [{"id": "q1"}]},
        )
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {"canonical_projection_dirty": False}
        db.add(module)
        await db.commit()
        await db.refresh(module)

        version = await svc_create_version(
            db,
            module.id,
            source="user",
            content_md="Version markdown",
            content_html="<p>Version markdown</p>",
            content_json={"version": 1, "blocks": []},
            notes_md="Version notes",
            speaker_notes_md="Version speaker notes",
            assessment={"questions": [{"id": "q1"}]},
        )
        await db.commit()

        calls = []

        async def fake_replace_content(**kwargs):
            calls.append(("content", kwargs["content_md"]))
            return {"module_id": str(module.id)}

        async def fake_replace_notes(**kwargs):
            calls.append(("notes", kwargs["notes_md"]))
            return {"module_id": str(module.id)}

        async def fake_replace_speaker_notes(**kwargs):
            calls.append(("speaker_notes", kwargs["speaker_notes_md"]))
            return {"module_id": str(module.id)}

        monkeypatch.setattr(
            "backend.services.editor_runtime.replace_module_projection_content",
            fake_replace_content,
        )
        monkeypatch.setattr(
            "backend.services.editor_runtime.replace_module_projection_notes",
            fake_replace_notes,
        )
        monkeypatch.setattr(
            "backend.services.editor_runtime.replace_module_projection_speaker_notes",
            fake_replace_speaker_notes,
        )

        resp = await client.post(
            f"/api/v1/materials/{test_material.id}/modules/{module.id}/restore",
            json={"version_number": version.version_number},
        )

        assert resp.status_code == 200
        assert calls == [
            ("content", "Version markdown"),
            ("notes", "Version notes"),
            ("speaker_notes", "Version speaker notes"),
        ]
        await db.refresh(test_material)
        assert test_material.generation_stats["canonical_projection_dirty"] is False

    async def test_restore_module_version_marks_manual_dirty_when_assessment_changes(
        self,
        client,
        db,
        test_material,
        monkeypatch,
    ):
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            canonical_module_id="mod_001",
            assessment={"questions": [{"id": "q-current"}]},
        )
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {"canonical_projection_dirty": False}
        db.add(module)
        await db.commit()
        await db.refresh(module)

        version = await svc_create_version(
            db,
            module.id,
            source="user",
            content_md="Version markdown",
            content_html="<p>Version markdown</p>",
            content_json={"version": 1, "blocks": []},
            notes_md="Version notes",
            speaker_notes_md="Version speaker notes",
            assessment={"questions": [{"id": "q-restored"}]},
        )
        await db.commit()

        async def fail_if_called(**_kwargs):
            raise AssertionError("Canonical overlay restore should not run for assessment restores")

        monkeypatch.setattr(
            "backend.services.editor_runtime.replace_module_projection_content",
            fail_if_called,
        )

        resp = await client.post(
            f"/api/v1/materials/{test_material.id}/modules/{module.id}/restore",
            json={"version_number": version.version_number},
        )

        assert resp.status_code == 200
        await db.refresh(module)
        await db.refresh(test_material)
        assert module.assessment == {"questions": [{"id": "q-restored"}]}
        assert module.is_manually_edited is True
        assert test_material.generation_stats["canonical_projection_dirty"] is True
        assert (
            "manual_dirty:restore_version_fields_not_representable_in_v15"
            in test_material.generation_stats["canonical_projection_dirty_reasons"]
        )
        assert test_material.generation_stats["canonical_projection_dirty_events"][-1][
            "fields"
        ] == ["assessment"]


class TestStructure:
    async def test_modify_structure(self, client, test_material):
        modules = [
            {"title": "Module A", "entities": ["ent1"]},
            {"title": "Module B", "entities": ["ent2"]},
        ]
        resp = await client.post(
            f"/api/v1/materials/{test_material.id}/structure/modify",
            json={"modules": modules},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["modules"]) == 2

    async def test_modify_structure_marks_canonical_material_dirty(self, client, db, test_material):
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {"canonical_projection_dirty": False}
        await db.commit()

        resp = await client.post(
            f"/api/v1/materials/{test_material.id}/structure/modify",
            json={"modules": [{"title": "Module A", "entities": ["ent1"]}]},
        )

        assert resp.status_code == 200
        await db.refresh(test_material)
        assert test_material.generation_stats["canonical_projection_dirty"] is True
        assert (
            "manual_dirty:structure_modify_not_representable_in_v15"
            in test_material.generation_stats["canonical_projection_dirty_reasons"]
        )

    async def test_approve_structure_wrong_status(self, client, test_material):
        # Material is "pending", not "awaiting_approval"
        resp = await client.post(f"/api/v1/materials/{test_material.id}/structure/approve")
        assert resp.status_code == 409


class TestExport:
    async def test_export_not_ready(self, client, test_material):
        resp = await client.post(
            f"/api/v1/materials/{test_material.id}/export",
            json={"format": "pdf"},
        )
        assert resp.status_code == 409  # material not in "ready" state

    async def test_export_invalid_format(self, client, db, test_material):
        test_material.status = "ready"
        await db.commit()

        resp = await client.post(
            f"/api/v1/materials/{test_material.id}/export",
            json={"format": "invalid_format"},
        )
        assert resp.status_code == 400

    async def test_export_canonical_dirty_blocks(self, client, db, test_material):
        test_material.status = "ready"
        test_material.package_id = "pkg_001"
        test_material.generation_stats = {
            "canonical_projection_dirty": True,
            "canonical_projection_dirty_reasons": ["module_updated_manually"],
        }
        await db.commit()

        resp = await client.post(
            f"/api/v1/materials/{test_material.id}/export",
            json={"format": "scorm12"},
        )
        assert resp.status_code == 409
        assert "diverged" in resp.json()["detail"]

    async def test_assemble_export_uses_canonical_package(
        self,
        db,
        mock_minio,
        test_user,
        test_material,
        monkeypatch,
    ):
        from backend.services.assembler import assemble_export

        test_material.status = "ready"
        test_material.package_id = "pkg_001"
        await db.commit()

        async def fake_canonical_export(*, db, minio_client, material, export_format, modules=None):
            assert export_format == "scorm12"
            assert modules == []
            return b"canonical-zip"

        monkeypatch.setattr(
            "backend.services.assembler._render_canonical_export_if_available",
            fake_canonical_export,
        )

        result = await assemble_export(
            db=db,
            minio_client=mock_minio,
            material_id=test_material.id,
            user_id=test_user.id,
            export_format="scorm12",
        )

        assert result["status"] == "ready"
        assert result["source"] == "canonical_package"
        assert result["file_size"] == len(b"canonical-zip")

    async def test_assemble_export_keeps_canonical_package_for_document_overlays(
        self,
        db,
        mock_minio,
        test_user,
        test_material,
        monkeypatch,
    ):
        from backend.services.assembler import assemble_export

        test_material.status = "ready"
        test_material.package_id = "pkg_001"
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            canonical_module_id="mod_001",
            overlay_ops_json=[
                {
                    "op": "append_block",
                    "block": {"id": "b2", "type": "paragraph", "html": "Nuovo", "outer_tag": "p"},
                }
            ],
            content_json={
                "version": 1,
                "blocks": [
                    {"id": "h1", "type": "heading", "level": 2, "text": "Titolo editoriale"},
                    {"id": "p1", "type": "paragraph", "html": "Nuovo", "outer_tag": "p"},
                ],
            },
            content_html="<p>Nuovo</p>",
            content_md="<p>Nuovo</p>",
        )
        db.add(module)
        await db.commit()

        async def fake_canonical_export(*, db, minio_client, material, export_format, modules=None):
            assert export_format == "scorm12"
            assert modules and modules[0].canonical_module_id == "mod_001"
            assert modules[0].overlay_ops_json
            return b"canonical-overlay-zip"

        monkeypatch.setattr(
            "backend.services.assembler._render_canonical_export_if_available",
            fake_canonical_export,
        )

        result = await assemble_export(
            db=db,
            minio_client=mock_minio,
            material_id=test_material.id,
            user_id=test_user.id,
            export_format="scorm12",
        )

        assert result["status"] == "ready"
        assert result["source"] == "canonical_package"
        assert result["file_size"] == len(b"canonical-overlay-zip")

    async def test_assemble_export_keeps_canonical_package_for_note_only_overlays(
        self,
        db,
        mock_minio,
        test_user,
        test_material,
        monkeypatch,
    ):
        from backend.services.assembler import assemble_export

        test_material.status = "ready"
        test_material.package_id = "pkg_001"
        module = MaterialModule(
            material_id=test_material.id,
            order_index=0,
            title="Module 1",
            canonical_module_id="mod_001",
            overlay_ops_json=[{"op": "replace_speaker_notes", "speaker_notes_md": "Cue relatore"}],
            speaker_notes_md="Cue relatore",
        )
        db.add(module)
        await db.commit()

        async def fake_canonical_export(*, db, minio_client, material, export_format, modules=None):
            assert export_format == "pptx"
            assert modules and modules[0].speaker_notes_md == "Cue relatore"
            return b"canonical-pptx"

        monkeypatch.setattr(
            "backend.services.assembler._render_canonical_export_if_available",
            fake_canonical_export,
        )

        result = await assemble_export(
            db=db,
            minio_client=mock_minio,
            material_id=test_material.id,
            user_id=test_user.id,
            export_format="pptx",
        )

        assert result["status"] == "ready"
        assert result["source"] == "canonical_package"
        assert result["file_size"] == len(b"canonical-pptx")
