import uuid

import pytest

from backend.models.document import Document
from backend.models.document_image_asset import DocumentImageAsset
from backend.models.material import Material, MaterialModule
from backend.models.project import ProjectDocument
from backend.services.course_config_adapter import (
    adapt_material_to_course_config,
    deserialize_course_config,
    serialize_course_config,
)
from backend.services.editor_runtime import (
    apply_presentation_patch,
    replace_module_projection_notes,
    replace_module_projection_speaker_notes,
    reset_module_overlays,
)
from backend.services.material_canonical_store import (
    get_material_canonical_state,
    persist_material_canonical_state,
)
from backend.services.material_generation_runtime import (
    apply_material_course_edit,
    generate_material,
    get_material_beat_image_candidates,
    regenerate_material_module,
)
from backend.services.package_projection import project_package_to_material_rows
from backend.services.project_knowledge_store import (
    ProjectKnowledgeBundle,
    build_document_ckb_from_v15_result,
    load_project_knowledge_bundle,
    persist_project_knowledge_base,
)
from vopa.v14.models.blueprint import (
    CourseArc,
    CourseBlueprint,
    ModuleBlueprint,
    ObjectiveBlueprint,
    ResolvedScope,
)
from vopa.v14.models.enums import BloomLevel, Tone
from vopa.v14.models.runtime import CoursePackage
from vopa.v14.storage.metadata import CKBMetadata


def _make_package() -> CoursePackage:
    return CoursePackage.from_dict(
        {
            "id": "pkg_test_001",
            "course_config_id": "cfg_test_001",
            "blueprint_id": "bp_test_001",
            "output_format": "full_course",
            "metadata": {
                "title": "Corso sicurezza",
                "language": "it",
                "estimated_duration_minutes": 45,
                "total_modules": 2,
                "difficulty": "base",
            },
            "learner_context": {
                "role": "operatori",
                "seniority": "entry",
                "assumed_knowledge": ["DPI"],
                "learning_context": "Ridurre gli errori operativi",
            },
            "course_opening": {
                "hook_type": "scenario",
                "hook_content": "Un incidente evitabile apre il corso.",
                "course_overview": "Panoramica delle procedure critiche.",
                "estimated_time_announcement": "45 minuti",
            },
            "course_closing": {
                "summary_points": ["Verifica sempre l'area", "Segui la checklist"],
                "closing_message": "Applica subito quanto appreso.",
                "next_steps": "Confrontati col tuo responsabile",
            },
            "glossary": [
                {
                    "term": "DPI",
                    "definition": "Dispositivi di protezione individuale",
                    "entity_id": "ent_dpi",
                },
            ],
            "modules": [
                {
                    "id": "mod_intro",
                    "sequence_order": 0,
                    "title": "Fondamenti",
                    "estimated_duration_minutes": 20,
                    "retrieval_context": {
                        "primary_entity_ids": ["ent_dpi"],
                        "context_entity_ids": ["ent_procedura"],
                        "primary_chunk_ids": ["chk_1"],
                        "supporting_chunk_ids": ["chk_2"],
                    },
                    "objectives": [
                        {
                            "id": "obj_1",
                            "statement": "Riconoscere i DPI obbligatori",
                            "bloom_level": "understand",
                            "entity_ids": ["ent_dpi"],
                            "verification_method": "question",
                            "verification_prompt": "Quali DPI sono richiesti?",
                            "success_criteria": "Elenca i DPI corretti",
                        }
                    ],
                    "skeleton": {
                        "beats": [
                            {
                                "id": "beat_1",
                                "sequence": 0,
                                "type": "teach",
                                "topic": "DPI essenziali",
                                "bloom_level": "understand",
                                "estimated_duration_seconds": 120,
                                "entity_ids": ["ent_dpi"],
                                "chunk_ids": ["chk_1"],
                                "content_points": [
                                    {
                                        "point": "Casco, guanti e occhiali",
                                        "source_chunk_id": "chk_1",
                                        "entity_ids": ["ent_dpi"],
                                    },
                                ],
                            },
                            {
                                "id": "beat_2",
                                "sequence": 1,
                                "type": "check",
                                "topic": "Verifica iniziale",
                                "bloom_level": "understand",
                                "estimated_duration_seconds": 60,
                                "entity_ids": ["ent_dpi"],
                                "chunk_ids": ["chk_1"],
                                "content_points": [],
                                "question": "Quale DPI protegge la vista?",
                                "expected_answer": "Gli occhiali protettivi",
                            },
                        ]
                    },
                    "assessment": {
                        "type": "mixed",
                        "passing_score": 0.7,
                        "questions": [
                            {
                                "id": "q1",
                                "bloom_level": "understand",
                                "objective_id": "obj_1",
                                "question_text": "Perché usare gli occhiali protettivi?",
                                "evaluation": {},
                                "source_chunk_id": "chk_1",
                                "source_citation": "p.1",
                            }
                        ],
                    },
                    "transition_in": "Partiamo dalle basi operative.",
                    "transition_out": "Ora passiamo al controllo finale.",
                },
                {
                    "id": "mod_checklist",
                    "sequence_order": 1,
                    "title": "Checklist operativa",
                    "estimated_duration_minutes": 25,
                    "retrieval_context": {
                        "primary_entity_ids": ["ent_checklist"],
                        "context_entity_ids": ["ent_dpi"],
                        "primary_chunk_ids": ["chk_3"],
                        "supporting_chunk_ids": [],
                    },
                    "objectives": [
                        {
                            "id": "obj_2",
                            "statement": "Applicare la checklist pre-turno",
                            "bloom_level": "apply",
                            "entity_ids": ["ent_checklist"],
                            "verification_method": "question",
                            "verification_prompt": "Quando esegui la checklist?",
                            "success_criteria": "Colloca la checklist nel momento corretto",
                        }
                    ],
                    "skeleton": {
                        "beats": [
                            {
                                "id": "beat_3",
                                "sequence": 0,
                                "type": "practice",
                                "topic": "Esecuzione della checklist",
                                "bloom_level": "apply",
                                "estimated_duration_seconds": 180,
                                "entity_ids": ["ent_checklist"],
                                "chunk_ids": ["chk_3"],
                                "content_points": [],
                                "scenario": "Inizio turno in reparto",
                                "task": "Esegui i controlli nell'ordine corretto",
                                "success_criteria": "Nessun passaggio saltato",
                            }
                        ]
                    },
                    "assessment": {"type": "mixed", "passing_score": 0.7, "questions": []},
                },
            ],
        }
    )


def _make_blueprint() -> CourseBlueprint:
    return CourseBlueprint(
        id="bp_test_001",
        course_config_id="cfg_test_001",
        resolved_scope=ResolvedScope(
            included_entity_ids=["ent_dpi", "ent_checklist"],
            context_entity_ids=["ent_procedura"],
        ),
        estimated_duration_minutes=45,
        modules=[
            ModuleBlueprint(
                id="mod_intro",
                sequence_order=0,
                title="Fondamenti",
                entity_ids=["ent_dpi"],
                objectives=[
                    ObjectiveBlueprint(
                        id="obj_1",
                        statement="Riconoscere i DPI obbligatori",
                        bloom_level=BloomLevel.UNDERSTAND,
                        source_entity_ids=["ent_dpi"],
                        source_chunk_ids=["chk_1"],
                    )
                ],
                estimated_duration_minutes=20,
            ),
            ModuleBlueprint(
                id="mod_checklist",
                sequence_order=1,
                title="Checklist operativa",
                entity_ids=["ent_checklist"],
                objectives=[
                    ObjectiveBlueprint(
                        id="obj_2",
                        statement="Applicare la checklist pre-turno",
                        bloom_level=BloomLevel.APPLY,
                        source_entity_ids=["ent_checklist"],
                        source_chunk_ids=["chk_3"],
                    )
                ],
                estimated_duration_minutes=25,
            ),
        ],
        course_arc=CourseArc(
            opening_hook="Scenario iniziale",
            course_goal="Ridurre incidenti",
            closing_message="Continua con la checklist",
        ),
    )


def test_course_config_adapter_maps_material_scope():
    selected_doc_id = uuid.uuid4()
    supporting_doc_id = uuid.uuid4()
    material = Material(
        project_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        org_id="org-test",
        material_type="course",
        title="Corso sicurezza",
        config={
            "target_audience": "operatori di linea",
            "level": "intermedio",
            "total_duration_hours": 2,
            "module_count": 5,
            "tone": "academic",
            "assessment_style": "quiz",
            "admin_instructions": {"force_include_entities": ["DPI"]},
        },
        source_document_ids=[selected_doc_id],
    )

    result = adapt_material_to_course_config(
        material,
        project_document_ids=[str(selected_doc_id), str(supporting_doc_id)],
    )

    assert result.config.voice.tone == Tone.FORMAL
    assert result.config.structure.target_duration_minutes == 120
    assert result.config.structure.max_modules == 5
    assert result.config.scope.source_documents[0].document_id == str(selected_doc_id)
    assert result.config.scope.source_documents[0].priority.value == "primary"
    assert result.config.scope.source_documents[1].document_id == str(supporting_doc_id)
    assert result.config.scope.source_documents[1].priority.value == "supporting"
    assert any("scoped document subset" in warning for warning in result.warnings)


def test_course_config_roundtrip_preserves_generation_contract():
    selected_doc_id = uuid.uuid4()
    material = Material(
        project_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        org_id="org-test",
        material_type="course",
        title="Corso sicurezza",
        config={
            "target_audience": "operatori di linea",
            "level": "intermedio",
            "total_duration_hours": 2,
            "module_count": 5,
            "tone": "academic",
            "assessment_style": "quiz",
            "admin_instructions": {"force_include_entities": ["DPI"]},
        },
        source_document_ids=[selected_doc_id],
    )

    adapted = adapt_material_to_course_config(
        material,
        project_document_ids=[str(selected_doc_id)],
    )

    restored = deserialize_course_config(serialize_course_config(adapted.config))

    assert restored.id == adapted.config.id
    assert restored.structure.max_modules == adapted.config.structure.max_modules
    assert restored.voice.tone == adapted.config.voice.tone
    assert restored.scope.source_documents[0].document_id == str(selected_doc_id)
    assert restored.assessment.assessment_style == adapted.config.assessment.assessment_style


@pytest.mark.asyncio
async def test_canonical_store_and_projection(db, test_material):
    package = _make_package()
    blueprint = _make_blueprint()

    state = await persist_material_canonical_state(
        db,
        test_material,
        ckb_id="project_test",
        course_config_json={"title": "Corso sicurezza"},
        blueprint=blueprint,
        package=package,
        review_state={"state": "draft"},
    )
    await project_package_to_material_rows(
        db,
        test_material,
        package,
        config_warnings=["bridge warning"],
    )
    await db.commit()

    persisted = await get_material_canonical_state(db, test_material.id)
    assert persisted is not None
    assert persisted.package_id == "pkg_test_001"
    assert state.package_version == 1

    modules = (
        (
            await db.execute(
                MaterialModule.__table__.select().where(
                    MaterialModule.material_id == test_material.id
                )
            )
        )
        .mappings()
        .all()
    )
    assert len(modules) == 2
    assert modules[0]["canonical_module_id"] == "mod_intro"
    assert "## Panoramica" in modules[0]["content_md"]
    assert "## Chiusura del corso" in modules[1]["content_md"]

    await db.refresh(test_material)
    assert test_material.status == "ready"
    assert test_material.ckb_id == "project_test"
    assert test_material.package_id == "pkg_test_001"
    assert test_material.proposed_structure["source"] == "v15_package_projection"


@pytest.mark.asyncio
async def test_package_projection_reapplies_presentation_overlays(db, test_material):
    package = _make_package()
    existing_module = MaterialModule(
        material_id=test_material.id,
        order_index=0,
        title="Fondamenti",
        canonical_module_id="mod_intro",
        overlay_ops_json=[
            {
                "op": "append_block",
                "block": {
                    "id": "overlay_callout",
                    "type": "callout",
                    "html": "Nota editoriale persistente",
                },
            }
        ],
    )
    db.add(existing_module)
    await db.commit()

    await project_package_to_material_rows(db, test_material, package)
    await db.refresh(existing_module)

    assert existing_module.base_content_json is not None
    assert existing_module.overlay_ops_json
    assert existing_module.is_manually_edited is True
    assert any(
        block.get("id") == "overlay_callout"
        for block in (existing_module.content_json or {}).get("blocks", [])
    )


@pytest.mark.asyncio
async def test_package_projection_reapplies_note_and_speaker_note_overlays(db, test_material):
    package = _make_package()
    existing_module = MaterialModule(
        material_id=test_material.id,
        order_index=0,
        title="Fondamenti",
        canonical_module_id="mod_intro",
        overlay_ops_json=[
            {"op": "replace_notes_md", "notes_md": "Nota editoriale persistente"},
            {"op": "replace_speaker_notes", "speaker_notes_md": "Cue relatore"},
        ],
    )
    db.add(existing_module)
    await db.commit()

    await project_package_to_material_rows(db, test_material, package)
    await db.refresh(existing_module)

    assert existing_module.base_notes_md is None
    assert existing_module.base_speaker_notes_md is None
    assert existing_module.notes_md == "Nota editoriale persistente"
    assert existing_module.speaker_notes_md == "Cue relatore"
    assert existing_module.is_manually_edited is True


@pytest.mark.asyncio
async def test_material_generation_runtime_persists_v15_state(
    db,
    test_material,
    test_project,
    test_document,
    mock_redis,
    monkeypatch,
):
    from backend.services import material_generation_runtime as runtime

    test_document.status = "ready"
    test_document.falkordb_graph_id = f"kg_{test_document.id}"
    db.add(ProjectDocument(project_id=test_project.id, document_id=test_document.id))
    test_material.source_document_ids = [test_document.id]
    test_material.status = "awaiting_approval"
    await db.commit()

    blueprint = _make_blueprint()
    package = _make_package()

    class FakeStore:
        def __init__(self, *, ckb_id, project_id, documents):
            self.ckb_id = ckb_id
            self.project_id = project_id
            self.documents = documents

        def load(self, ckb_id):
            assert ckb_id == self.ckb_id
            return object(), None

    class FakeGenerationService:
        def generate_blueprint_from_stored(self, ckb_id, config):
            assert ckb_id.startswith("project_")
            assert config.title
            return blueprint

        def get_review_state(self, _package):
            return {"state": "draft", "edit_count": 0, "audit_count": 0}

    class FakePipeline:
        def generate_package(self, config, generated_blueprint):
            assert generated_blueprint.id == blueprint.id
            assert config.output_format == "full_course"
            return package

    monkeypatch.setattr(runtime, "GraphBackedCKBStore", FakeStore)
    monkeypatch.setattr(
        runtime, "create_generation_service", lambda **kwargs: FakeGenerationService()
    )
    monkeypatch.setattr(
        runtime, "create_generation_pipeline", lambda *args, **kwargs: FakePipeline()
    )

    result = await generate_material(db, mock_redis, test_material.id)

    await db.refresh(test_material)
    state = await get_material_canonical_state(db, test_material.id)

    assert result["modules_generated"] == 2
    assert result["package_id"] == "pkg_test_001"
    assert test_material.status == "ready"
    assert test_material.package_id == "pkg_test_001"
    assert state is not None
    assert state.blueprint_id == "bp_test_001"


@pytest.mark.asyncio
async def test_canonical_module_regeneration_updates_package_and_projection(
    db,
    test_material,
    test_project,
    test_document,
    mock_redis,
    monkeypatch,
):
    from backend.services import material_generation_runtime as runtime

    test_document.status = "ready"
    test_document.falkordb_graph_id = f"kg_{test_document.id}"
    db.add(ProjectDocument(project_id=test_project.id, document_id=test_document.id))
    test_material.status = "ready"
    test_material.source_document_ids = [test_document.id]
    test_material.generation_stats = {
        "canonical_projection_dirty": False,
        "config_warnings": ["bridge warning"],
    }
    await db.commit()

    adapted = adapt_material_to_course_config(
        test_material,
        project_document_ids=[str(test_document.id)],
    )
    package = _make_package()
    blueprint = _make_blueprint()

    await persist_material_canonical_state(
        db,
        test_material,
        ckb_id=f"project_{test_project.id}",
        course_config_json=serialize_course_config(adapted.config),
        blueprint=blueprint,
        package=package,
        review_state={"state": "draft"},
    )
    module = MaterialModule(
        material_id=test_material.id,
        order_index=0,
        title="Fondamenti",
        canonical_module_id="mod_intro",
        content_md="Vecchio contenuto",
        is_manually_edited=True,
    )
    db.add(module)
    await db.commit()
    await db.refresh(module)

    updated_package = _make_package()
    updated_package.modules[0].title = "Fondamenti rigenerati"
    updated_package.modules[0].skeleton.beats[0].content_points[0].point = "Nuovo focus operativo"
    captured = {}

    class FakeStore:
        def __init__(self, *, ckb_id, project_id, documents):
            self.ckb_id = ckb_id
            self.project_id = project_id
            self.documents = documents

    class FakeGenerationService:
        def apply_edit(self, ckb_id, current_package, edit, config):
            captured["ckb_id"] = ckb_id
            captured["edit"] = edit
            captured["config_title"] = config.title
            assert current_package.id == package.id
            return updated_package

        def get_review_state(self, _package):
            return {"state": "draft", "edit_count": 1, "audit_count": 1}

    monkeypatch.setattr(runtime, "GraphBackedCKBStore", FakeStore)
    monkeypatch.setattr(
        runtime, "create_generation_service", lambda **kwargs: FakeGenerationService()
    )

    result = await regenerate_material_module(
        db=db,
        redis_conn=mock_redis,
        material_id=test_material.id,
        module_id=module.id,
        request={
            "instructions": "Rendi il modulo piu operativo",
            "regeneration_scope": "full_module",
            "rewrite_mode": "deepen",
            "preserve": ["notes", "speaker_notes"],
            "target_bloom_level": "analyze",
            "retrieval_scope": "project_context",
            "reason": "Aggiorna il taglio del modulo",
        },
    )

    await db.refresh(test_material)
    await db.refresh(module)
    state = await get_material_canonical_state(db, test_material.id)

    assert result["status"] == "regenerated"
    assert result["module_idx"] == 0
    assert result["regeneration_scope"] == "full_module"
    assert result["rewrite_mode"] == "deepen"
    assert result["target_bloom_level"] == "analyze"
    assert result["retrieval_scope"] == "project_context"
    assert captured["edit"].operation.value == "regenerate_module"
    assert captured["edit"].params == {
        "module_idx": 0,
        "canonical_module_id": "mod_intro",
        "regeneration_scope": "full_module",
        "target_beat_indices": None,
        "rewrite_mode": "deepen",
        "preserve": ["notes", "speaker_notes"],
        "target_bloom_level": "analyze",
        "retrieval_scope": "project_context",
        "instructions": "Rendi il modulo piu operativo",
        "reason": "Aggiorna il taglio del modulo",
    }
    assert captured["edit"].reason == "Aggiorna il taglio del modulo"
    assert module.title == "Fondamenti rigenerati"
    assert "Nuovo focus operativo" in (module.content_md or "")
    assert module.is_manually_edited is False
    assert test_material.generation_stats["canonical_projection_dirty"] is False
    assert test_material.generation_stats["canonical_state_version"] == 2
    assert state is not None
    assert state.package_version == 2
    assert (
        state.package_json["generation_metadata"]["last_semantic_edit"]["instruction_handling"]
        == "typed_regeneration_contract"
    )
    assert (
        state.package_json["generation_metadata"]["last_semantic_edit"]["params"]["retrieval_scope"]
        == "project_context"
    )


@pytest.mark.asyncio
async def test_regenerate_material_module_passes_beats_subset_contract(
    db,
    mock_redis,
    test_material,
    test_project,
    test_document,
    monkeypatch,
):
    from backend.services import material_generation_runtime as runtime

    test_document.status = "ready"
    test_document.falkordb_graph_id = f"kg_{test_document.id}"
    db.add(ProjectDocument(project_id=test_project.id, document_id=test_document.id))
    test_material.status = "ready"
    test_material.source_document_ids = [test_document.id]
    test_material.generation_stats = {"canonical_projection_dirty": False}
    await db.commit()

    adapted = adapt_material_to_course_config(
        test_material,
        project_document_ids=[str(test_document.id)],
    )
    package = _make_package()
    blueprint = _make_blueprint()

    await persist_material_canonical_state(
        db,
        test_material,
        ckb_id=f"project_{test_project.id}",
        course_config_json=serialize_course_config(adapted.config),
        blueprint=blueprint,
        package=package,
        review_state={"state": "draft"},
    )
    module = MaterialModule(
        material_id=test_material.id,
        order_index=0,
        title="Fondamenti",
        canonical_module_id="mod_intro",
        content_md="Vecchio contenuto",
    )
    db.add(module)
    await db.commit()
    await db.refresh(module)

    updated_package = _make_package()
    captured = {}

    class FakeStore:
        def __init__(self, *, ckb_id, project_id, documents):
            self.ckb_id = ckb_id
            self.project_id = project_id
            self.documents = documents

    class FakeGenerationService:
        def apply_edit(self, ckb_id, current_package, edit, config):
            captured["edit"] = edit
            assert current_package.id == package.id
            return updated_package

        def get_review_state(self, _package):
            return {"state": "draft", "edit_count": 1, "audit_count": 1}

    monkeypatch.setattr(runtime, "GraphBackedCKBStore", FakeStore)
    monkeypatch.setattr(
        runtime, "create_generation_service", lambda **kwargs: FakeGenerationService()
    )

    result = await regenerate_material_module(
        db=db,
        redis_conn=mock_redis,
        material_id=test_material.id,
        module_id=module.id,
        request={
            "instructions": "Rigenera solo i beat centrali",
            "regeneration_scope": "beats_subset",
            "target_beat_indices": [0, 1],
            "rewrite_mode": "simplify",
            "preserve": ["assessment"],
            "retrieval_scope": "module_plus_neighbors",
        },
    )

    assert result["status"] == "regenerated"
    assert result["regeneration_scope"] == "beats_subset"
    assert result["target_beat_indices"] == [0, 1]
    assert captured["edit"].params["regeneration_scope"] == "beats_subset"
    assert captured["edit"].params["target_beat_indices"] == [0, 1]
    assert captured["edit"].params["rewrite_mode"] == "simplify"
    assert captured["edit"].params["preserve"] == ["assessment"]
    assert captured["edit"].params["retrieval_scope"] == "module_plus_neighbors"


@pytest.mark.asyncio
async def test_apply_material_course_edit_renames_module_canonically(
    db,
    test_material,
    test_project,
    test_document,
    monkeypatch,
):
    from backend.services import material_generation_runtime as runtime

    test_document.status = "ready"
    test_document.falkordb_graph_id = f"kg_{test_document.id}"
    db.add(ProjectDocument(project_id=test_project.id, document_id=test_document.id))
    test_material.status = "ready"
    test_material.source_document_ids = [test_document.id]
    test_material.generation_stats = {"canonical_projection_dirty": False}
    await db.commit()

    adapted = adapt_material_to_course_config(
        test_material,
        project_document_ids=[str(test_document.id)],
    )
    package = _make_package()
    blueprint = _make_blueprint()

    await persist_material_canonical_state(
        db,
        test_material,
        ckb_id=f"project_{test_project.id}",
        course_config_json=serialize_course_config(adapted.config),
        blueprint=blueprint,
        package=package,
        review_state={"state": "draft"},
    )
    module = MaterialModule(
        material_id=test_material.id,
        order_index=0,
        title="Fondamenti",
        canonical_module_id="mod_intro",
        content_md="Vecchio contenuto",
    )
    db.add(module)
    await db.commit()
    await db.refresh(module)

    updated_package = _make_package()
    updated_package.modules[0].title = "Fondamenti rinominati"
    captured = {}

    class FakeStore:
        def __init__(self, *, ckb_id, project_id, documents):
            self.ckb_id = ckb_id
            self.project_id = project_id
            self.documents = documents

    class FakeGenerationService:
        def apply_edit(self, ckb_id, current_package, edit, config):
            captured["ckb_id"] = ckb_id
            captured["edit"] = edit
            captured["config_title"] = config.title
            assert current_package.id == package.id
            return updated_package

        def get_review_state(self, _package):
            return {"state": "draft", "edit_count": 1, "audit_count": 1}

    monkeypatch.setattr(runtime, "GraphBackedCKBStore", FakeStore)
    monkeypatch.setattr(
        runtime, "create_generation_service", lambda **kwargs: FakeGenerationService()
    )

    result = await apply_material_course_edit(
        db=db,
        material_id=test_material.id,
        operation_type="rename_module",
        params={"module_id": str(module.id), "new_title": "Fondamenti rinominati"},
        reason="Rename from editor",
    )

    await db.refresh(test_material)
    await db.refresh(module)
    state = await get_material_canonical_state(db, test_material.id)

    assert result["operation"] == "rename_module"
    assert captured["edit"].params["module_idx"] == 0
    assert captured["edit"].params["new_title"] == "Fondamenti rinominati"
    assert module.title == "Fondamenti rinominati"
    assert test_material.generation_stats["canonical_projection_dirty"] is False
    assert state is not None
    assert state.package_version == 2
    assert (
        state.package_json["generation_metadata"]["last_semantic_edit"]["operation"]
        == "rename_module"
    )


@pytest.mark.asyncio
async def test_apply_material_course_edit_merges_modules_canonically(
    db,
    test_material,
    test_project,
    test_document,
    monkeypatch,
):
    from backend.services import material_generation_runtime as runtime

    test_document.status = "ready"
    test_document.falkordb_graph_id = f"kg_{test_document.id}"
    db.add(ProjectDocument(project_id=test_project.id, document_id=test_document.id))
    test_material.status = "ready"
    test_material.source_document_ids = [test_document.id]
    test_material.generation_stats = {"canonical_projection_dirty": False}
    await db.commit()

    adapted = adapt_material_to_course_config(
        test_material,
        project_document_ids=[str(test_document.id)],
    )
    package = _make_package()
    blueprint = _make_blueprint()

    await persist_material_canonical_state(
        db,
        test_material,
        ckb_id=f"project_{test_project.id}",
        course_config_json=serialize_course_config(adapted.config),
        blueprint=blueprint,
        package=package,
        review_state={"state": "draft"},
    )
    module_a = MaterialModule(
        material_id=test_material.id,
        order_index=0,
        title="Fondamenti",
        canonical_module_id="mod_intro",
        content_md="Vecchio contenuto A",
    )
    module_b = MaterialModule(
        material_id=test_material.id,
        order_index=1,
        title="Checklist operativa",
        canonical_module_id="mod_checklist",
        content_md="Vecchio contenuto B",
    )
    db.add_all([module_a, module_b])
    await db.commit()
    await db.refresh(module_a)
    await db.refresh(module_b)

    updated_package = _make_package()
    updated_package.modules = [updated_package.modules[0]]
    updated_package.modules[0].title = "Fondamenti + Checklist"
    captured = {}

    class FakeStore:
        def __init__(self, *, ckb_id, project_id, documents):
            self.ckb_id = ckb_id
            self.project_id = project_id
            self.documents = documents

    class FakeGenerationService:
        def apply_edit(self, ckb_id, current_package, edit, config):
            captured["ckb_id"] = ckb_id
            captured["edit"] = edit
            captured["config_title"] = config.title
            assert current_package.id == package.id
            return updated_package

        def get_review_state(self, _package):
            return {"state": "draft", "edit_count": 1, "audit_count": 1}

    monkeypatch.setattr(runtime, "GraphBackedCKBStore", FakeStore)
    monkeypatch.setattr(
        runtime, "create_generation_service", lambda **kwargs: FakeGenerationService()
    )

    result = await apply_material_course_edit(
        db=db,
        material_id=test_material.id,
        operation_type="merge_modules",
        params={"module_ids": [str(module_a.id), str(module_b.id)]},
        reason="Merge adjacent modules",
    )

    await db.refresh(test_material)
    state = await get_material_canonical_state(db, test_material.id)
    modules = (
        (
            await db.execute(
                MaterialModule.__table__.select().where(
                    MaterialModule.material_id == test_material.id
                )
            )
        )
        .mappings()
        .all()
    )

    assert result["operation"] == "merge_modules"
    assert captured["edit"].params["module_indices"] == [0, 1]
    assert captured["edit"].params["canonical_module_ids"] == ["mod_intro", "mod_checklist"]
    assert len(modules) == 1
    assert modules[0]["title"] == "Fondamenti + Checklist"
    assert test_material.generation_stats["canonical_projection_dirty"] is False
    assert state is not None
    assert state.package_version == 2
    assert (
        state.package_json["generation_metadata"]["last_semantic_edit"]["operation"]
        == "merge_modules"
    )


@pytest.mark.asyncio
async def test_apply_presentation_patch_persists_overlay_and_resolved_projection(
    db,
    test_material,
):
    test_material.package_id = "pkg_test_001"
    test_material.generation_stats = {"canonical_projection_dirty": False}
    module = MaterialModule(
        material_id=test_material.id,
        order_index=0,
        title="Module 1",
        canonical_module_id="mod_001",
        base_content_json={
            "version": 1,
            "blocks": [
                {"id": "b1", "type": "heading", "level": 2, "text": "Titolo"},
            ],
        },
        content_json={
            "version": 1,
            "blocks": [
                {"id": "b1", "type": "heading", "level": 2, "text": "Titolo"},
            ],
        },
    )
    db.add(module)
    await db.commit()

    result = await apply_presentation_patch(
        db,
        test_material.id,
        module.id,
        [
            {
                "op": "append_block",
                "block": {
                    "id": "b2",
                    "type": "paragraph",
                    "html": "Testo editoriale",
                    "outer_tag": "p",
                },
            }
        ],
        reason="Aggiungi testo",
    )

    await db.refresh(module)
    await db.refresh(test_material)

    assert result["has_overlays"] is True
    assert module.overlay_ops_json
    assert module.projection_version == 2
    assert "Testo editoriale" in (module.content_html or "")
    assert test_material.generation_stats["has_presentation_overlays"] is True


@pytest.mark.asyncio
async def test_replace_module_projection_notes_persists_overlay_and_resolution(
    db,
    test_material,
):
    test_material.package_id = "pkg_test_001"
    test_material.generation_stats = {"canonical_projection_dirty": False}
    module = MaterialModule(
        material_id=test_material.id,
        order_index=0,
        title="Module 1",
        canonical_module_id="mod_001",
        base_content_json={"version": 1, "blocks": []},
        content_json={"version": 1, "blocks": []},
        base_notes_md="Base notes",
        notes_md="Base notes",
    )
    db.add(module)
    await db.commit()

    result = await replace_module_projection_notes(
        db,
        test_material.id,
        module.id,
        notes_md="Edited notes",
        reason="Aggiorna note",
    )

    await db.refresh(module)
    await db.refresh(test_material)

    assert module.notes_md == "Edited notes"
    assert module.overlay_ops_json == [{"op": "replace_notes_md", "notes_md": "Edited notes"}]
    assert result["resolved_notes_md"] == "Edited notes"
    assert test_material.generation_stats["has_presentation_overlays"] is True


@pytest.mark.asyncio
async def test_replace_module_projection_speaker_notes_persists_overlay_and_resolution(
    db,
    test_material,
):
    test_material.package_id = "pkg_test_001"
    test_material.generation_stats = {"canonical_projection_dirty": False}
    module = MaterialModule(
        material_id=test_material.id,
        order_index=0,
        title="Module 1",
        canonical_module_id="mod_001",
        base_content_json={"version": 1, "blocks": []},
        content_json={"version": 1, "blocks": []},
        base_speaker_notes_md=None,
        speaker_notes_md=None,
    )
    db.add(module)
    await db.commit()

    result = await replace_module_projection_speaker_notes(
        db,
        test_material.id,
        module.id,
        speaker_notes_md="Speaker cues",
        reason="Aggiorna speaker notes",
    )

    await db.refresh(module)
    await db.refresh(test_material)

    assert module.speaker_notes_md == "Speaker cues"
    assert module.overlay_ops_json == [
        {"op": "replace_speaker_notes", "speaker_notes_md": "Speaker cues"}
    ]
    assert result["resolved_speaker_notes_md"] == "Speaker cues"
    assert test_material.generation_stats["has_presentation_overlays"] is True


@pytest.mark.asyncio
async def test_reset_module_overlays_preserves_material_overlay_flag_when_other_modules_still_have_overlays(
    db,
    test_material,
):
    test_material.package_id = "pkg_test_001"
    test_material.generation_stats = {"canonical_projection_dirty": False}
    module_a = MaterialModule(
        material_id=test_material.id,
        order_index=0,
        title="Module A",
        canonical_module_id="mod_a",
        base_content_json={
            "version": 1,
            "blocks": [{"id": "a1", "type": "paragraph", "html": "Base A"}],
        },
        content_json={
            "version": 1,
            "blocks": [{"id": "a1", "type": "paragraph", "html": "Base A"}],
        },
        overlay_ops_json=[
            {"op": "append_block", "block": {"id": "a2", "type": "paragraph", "html": "Overlay A"}}
        ],
    )
    module_b = MaterialModule(
        material_id=test_material.id,
        order_index=1,
        title="Module B",
        canonical_module_id="mod_b",
        base_content_json={
            "version": 1,
            "blocks": [{"id": "b1", "type": "paragraph", "html": "Base B"}],
        },
        content_json={
            "version": 1,
            "blocks": [{"id": "b1", "type": "paragraph", "html": "Base B"}],
        },
        overlay_ops_json=[
            {"op": "append_block", "block": {"id": "b2", "type": "paragraph", "html": "Overlay B"}}
        ],
    )
    db.add_all([module_a, module_b])
    await db.commit()

    await reset_module_overlays(
        db,
        test_material.id,
        module_a.id,
        reason="Reset A",
    )

    await db.refresh(module_a)
    await db.refresh(module_b)
    await db.refresh(test_material)

    assert module_a.overlay_ops_json == []
    assert module_b.overlay_ops_json
    assert test_material.generation_stats["has_presentation_overlays"] is True


class _FakeMinioResponse:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload

    async def read(self) -> bytes:
        return self.payload

    def close(self) -> None:
        return None

    def release(self) -> None:
        return None


class _FakeMinio:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}

    async def put_object(self, *, bucket_name, object_name, data, length, content_type):  # noqa: ARG002
        self.objects[(bucket_name, object_name)] = data.read(length)

    async def get_object(self, bucket_name, object_name):
        return _FakeMinioResponse(self.objects[(bucket_name, object_name)])


@pytest.mark.asyncio
async def test_project_knowledge_store_roundtrip(db, test_project, test_document):
    test_document.status = "ready"
    test_document.detected_language = "it"
    db.add(ProjectDocument(project_id=test_project.id, document_id=test_document.id))
    await db.commit()

    ckb = build_document_ckb_from_v15_result(
        test_document,
        result={
            "entities": [
                {
                    "name": "DPI",
                    "type": "concept",
                    "definition": "Dispositivi di protezione individuale",
                    "aliases": ["Dispositivi DPI"],
                    "confidence": 0.9,
                    "importance_score": 0.8,
                    "provenance": [{"page": 1}],
                }
            ],
            "relations": [],
        },
        chunks=[{"chunk_id": "page_1", "text": "Casco e guanti", "page": 1}],
    )
    metadata = CKBMetadata.from_ckb(
        ckb,
        ckb_id=f"project_{test_project.id}",
        name=f"project_{test_project.id}",
        parser_used="v15_project_ingestion",
        extraction_model="15.3",
    )
    fake_minio = _FakeMinio()

    persisted = await persist_project_knowledge_base(
        db,
        fake_minio,
        test_project,
        ckb,
        metadata,
        [test_document.id],
        graph_name=f"project_{test_project.id}",
        ingestion_stats_json={"entity_count": 1},
    )
    bundle = await load_project_knowledge_bundle(db, fake_minio, test_project.id)

    assert persisted.version == 1
    assert bundle is not None
    assert bundle.record.ckb_id == f"project_{test_project.id}"
    assert list(bundle.ckb.documents.keys()) == [str(test_document.id)]
    assert any(entity.canonical_name == "DPI" for entity in bundle.ckb.entities.values())


@pytest.mark.asyncio
async def test_generate_material_prefers_persisted_project_ckb(
    db,
    test_material,
    test_project,
    test_document,
    mock_redis,
    monkeypatch,
):
    from backend.services import material_generation_runtime as runtime

    test_document.status = "ready"
    test_document.detected_language = "it"
    db.add(ProjectDocument(project_id=test_project.id, document_id=test_document.id))
    test_material.source_document_ids = [test_document.id]
    test_material.status = "awaiting_approval"
    await db.commit()

    ckb = build_document_ckb_from_v15_result(
        test_document,
        result={
            "entities": [
                {
                    "name": "DPI",
                    "type": "concept",
                    "definition": "Dispositivi di protezione individuale",
                    "aliases": [],
                    "confidence": 0.9,
                    "importance_score": 0.8,
                    "provenance": [{"page": 1}],
                }
            ],
            "relations": [],
        },
        chunks=[{"chunk_id": "page_1", "text": "Casco e guanti", "page": 1}],
    )
    metadata = CKBMetadata.from_ckb(
        ckb,
        ckb_id=f"project_{test_project.id}",
        name=f"project_{test_project.id}",
        parser_used="v15_project_ingestion",
        extraction_model="15.3",
    )
    bundle = ProjectKnowledgeBundle(
        record=type(
            "R",
            (),
            {
                "project_id": test_project.id,
                "ckb_id": metadata.ckb_id,
                "document_ids": [test_document.id],
            },
        )(),
        ckb=ckb,
        metadata=metadata,
    )
    blueprint = _make_blueprint()
    package = _make_package()
    captured = {}

    async def fake_load_project_knowledge_bundle(db, minio_client, project_id):  # noqa: ARG001
        assert project_id == test_project.id
        return bundle

    class ForbiddenGraphStore:
        def __init__(self, *args, **kwargs):  # noqa: D401, ANN002, ANN003
            raise AssertionError("Graph fallback should not be used when project CKB is persisted")

    class FakeGenerationService:
        def __init__(self, store):
            self.store = store

        def generate_blueprint_from_stored(self, ckb_id, config):
            captured["store_class"] = self.store.__class__.__name__
            loaded_ckb, loaded_metadata = self.store.load(ckb_id)
            captured["ckb_docs"] = list(loaded_ckb.documents.keys())
            captured["loaded_ckb_id"] = loaded_metadata.ckb_id
            assert config.title
            return blueprint

        def get_review_state(self, _package):
            return {"state": "draft", "edit_count": 0, "audit_count": 0}

    class FakePipeline:
        def generate_package(self, config, generated_blueprint):
            assert generated_blueprint.id == blueprint.id
            assert config.output_format == "full_course"
            return package

    monkeypatch.setattr(
        runtime, "load_project_knowledge_bundle", fake_load_project_knowledge_bundle
    )
    monkeypatch.setattr(runtime, "GraphBackedCKBStore", ForbiddenGraphStore)
    monkeypatch.setattr(
        runtime,
        "create_generation_service",
        lambda **kwargs: FakeGenerationService(kwargs["store"]),
    )
    monkeypatch.setattr(
        runtime, "create_generation_pipeline", lambda *args, **kwargs: FakePipeline()
    )

    result = await generate_material(db, mock_redis, test_material.id)

    await db.refresh(test_material)
    assert result["ckb_id"] == metadata.ckb_id
    assert captured["store_class"] == "InMemoryCKBStore"
    assert captured["ckb_docs"] == [str(test_document.id)]
    assert test_material.generation_stats["ckb_bridge"]["mode"] == "persisted_project_ckb"


@pytest.mark.asyncio
async def test_get_material_beat_image_candidates_respects_material_source_documents(
    db,
    test_material,
    test_project,
    test_document,
):
    from backend.services import material_generation_runtime as runtime

    other_document = Document(
        user_id=test_material.user_id,
        org_id=test_material.org_id,
        filename="other.pdf",
        original_filename="other.pdf",
        mime_type="application/pdf",
        size_bytes=4096,
        minio_path=f"{test_material.user_id}/documents/{uuid.uuid4()}/other.pdf",
        status="ready",
    )
    db.add(other_document)
    await db.flush()

    db.add_all(
        [
            ProjectDocument(project_id=test_project.id, document_id=test_document.id),
            ProjectDocument(project_id=test_project.id, document_id=other_document.id),
        ]
    )
    test_material.status = "ready"
    test_material.source_document_ids = [test_document.id]
    test_material.generation_stats = {"canonical_projection_dirty": False}

    package = _make_package()
    entity_id = runtime._stable_entity_id("DPI")
    package.modules[0].skeleton.beats[0].entity_ids = [entity_id]
    package.modules[0].objectives[0].entity_ids = [entity_id]
    blueprint = _make_blueprint()
    adapted = adapt_material_to_course_config(
        test_material,
        project_document_ids=[str(test_document.id)],
    )
    await persist_material_canonical_state(
        db,
        test_material,
        ckb_id=f"project_{test_project.id}",
        course_config_json=serialize_course_config(adapted.config),
        blueprint=blueprint,
        package=package,
        review_state={"state": "draft"},
    )

    selected_asset = DocumentImageAsset(
        document_id=test_document.id,
        user_id=test_material.user_id,
        image_id="img-selected",
        page=1,
        image_index=0,
        heading="DPI obbligatori",
        sha256="1" * 64,
        minio_path="images/selected.png",
        mime_type="image/png",
        analysis_status="ready",
        analysis_confidence=0.9,
        candidate_entities=["DPI"],
    )
    excluded_asset = DocumentImageAsset(
        document_id=other_document.id,
        user_id=test_material.user_id,
        image_id="img-excluded",
        page=2,
        image_index=0,
        heading="DPI fuori scope",
        sha256="2" * 64,
        minio_path="images/excluded.png",
        mime_type="image/png",
        analysis_status="ready",
        analysis_confidence=0.95,
        candidate_entities=["DPI"],
    )
    db.add_all([selected_asset, excluded_asset])
    await db.commit()

    payload = await get_material_beat_image_candidates(
        db=db,
        material_id=test_material.id,
        beat_id="beat_1",
    )

    assert payload["beat"]["id"] == "beat_1"
    assert [item["document_image_asset_id"] for item in payload["candidates"]] == [
        str(selected_asset.id)
    ]


@pytest.mark.asyncio
async def test_apply_material_course_edit_replaces_beat_visual_asset_canonically(
    db,
    test_material,
    test_project,
    test_document,
    monkeypatch,
):
    from backend.services import material_generation_runtime as runtime
    from vopa.v14.services.generation_service import GenerationService

    test_document.status = "ready"
    test_document.falkordb_graph_id = f"kg_{test_document.id}"
    db.add(ProjectDocument(project_id=test_project.id, document_id=test_document.id))
    test_material.status = "ready"
    test_material.source_document_ids = [test_document.id]
    test_material.generation_stats = {"canonical_projection_dirty": False}

    package = _make_package()
    entity_id = runtime._stable_entity_id("DPI")
    package.modules[0].skeleton.beats[0].entity_ids = [entity_id]
    package.modules[0].objectives[0].entity_ids = [entity_id]
    blueprint = _make_blueprint()
    adapted = adapt_material_to_course_config(
        test_material,
        project_document_ids=[str(test_document.id)],
    )
    await persist_material_canonical_state(
        db,
        test_material,
        ckb_id=f"project_{test_project.id}",
        course_config_json=serialize_course_config(adapted.config),
        blueprint=blueprint,
        package=package,
        review_state={"state": "draft"},
    )

    image = DocumentImageAsset(
        document_id=test_document.id,
        user_id=test_material.user_id,
        image_id="img-manual",
        page=1,
        image_index=0,
        heading="DPI manuale",
        sha256="3" * 64,
        minio_path="images/manual.png",
        mime_type="image/png",
        analysis_status="ready",
        analysis_confidence=0.88,
        candidate_entities=["DPI"],
    )
    db.add(image)
    await db.commit()

    class DummyStore:
        def load(self, _ckb_id):  # pragma: no cover - lightweight ops should not call load
            raise AssertionError("load() should not be used for lightweight beat visual edits")

    async def fake_load_project_ckb_store(*args, **kwargs):
        return f"project_{test_project.id}", DummyStore(), "persisted_project_ckb"

    monkeypatch.setattr(runtime, "_load_project_ckb_store", fake_load_project_ckb_store)
    monkeypatch.setattr(
        runtime,
        "create_generation_service",
        lambda **kwargs: GenerationService(store=kwargs["store"]),
    )

    result = await apply_material_course_edit(
        db=db,
        material_id=test_material.id,
        operation_type="replace_beat_visual_asset",
        params={"beat_id": "beat_1", "document_image_asset_id": str(image.id)},
        reason="Manual visual selection",
    )

    state = await get_material_canonical_state(db, test_material.id)
    beat = CoursePackage.from_dict(state.package_json).modules[0].skeleton.beats[0]

    assert result["operation"] == "replace_beat_visual_asset"
    assert beat.visual_asset_state == "manual_selected"
    assert beat.visual_assets[0].document_image_asset_id == str(image.id)
    assert beat.visual_assets[0].selection_mode == "manual"


@pytest.mark.asyncio
async def test_apply_material_course_edit_enable_auto_reselects_visual_asset(
    db,
    test_material,
    test_project,
    test_document,
    monkeypatch,
):
    from backend.services import material_generation_runtime as runtime
    from vopa.v14.models.runtime import VisualAssetRef
    from vopa.v14.services.generation_service import GenerationService

    test_document.status = "ready"
    test_document.falkordb_graph_id = f"kg_{test_document.id}"
    db.add(ProjectDocument(project_id=test_project.id, document_id=test_document.id))
    test_material.status = "ready"
    test_material.source_document_ids = [test_document.id]
    test_material.generation_stats = {"canonical_projection_dirty": False}

    package = _make_package()
    entity_id = runtime._stable_entity_id("DPI")
    package.modules[0].skeleton.beats[0].entity_ids = [entity_id]
    package.modules[0].objectives[0].entity_ids = [entity_id]
    package.modules[0].skeleton.beats[0].visual_asset_state = "manual_suppressed"
    package.modules[0].skeleton.beats[0].visual_assets = [
        VisualAssetRef(document_image_asset_id="stale-image", selection_mode="manual")
    ]
    blueprint = _make_blueprint()
    adapted = adapt_material_to_course_config(
        test_material,
        project_document_ids=[str(test_document.id)],
    )
    await persist_material_canonical_state(
        db,
        test_material,
        ckb_id=f"project_{test_project.id}",
        course_config_json=serialize_course_config(adapted.config),
        blueprint=blueprint,
        package=package,
        review_state={"state": "draft"},
    )

    image = DocumentImageAsset(
        document_id=test_document.id,
        user_id=test_material.user_id,
        image_id="img-auto",
        page=1,
        image_index=0,
        heading="DPI auto",
        sha256="4" * 64,
        minio_path="images/auto.png",
        mime_type="image/png",
        analysis_status="ready",
        analysis_confidence=0.91,
        candidate_entities=["DPI"],
    )
    db.add(image)
    await db.commit()

    class DummyStore:
        def load(self, _ckb_id):  # pragma: no cover - lightweight ops should not call load
            raise AssertionError("load() should not be used for lightweight beat visual edits")

    async def fake_load_project_ckb_store(*args, **kwargs):
        return f"project_{test_project.id}", DummyStore(), "persisted_project_ckb"

    monkeypatch.setattr(runtime, "_load_project_ckb_store", fake_load_project_ckb_store)
    monkeypatch.setattr(
        runtime,
        "create_generation_service",
        lambda **kwargs: GenerationService(store=kwargs["store"]),
    )

    result = await apply_material_course_edit(
        db=db,
        material_id=test_material.id,
        operation_type="enable_auto_beat_visual_asset",
        params={"beat_id": "beat_1"},
        reason="Re-enable auto visual selection",
    )

    state = await get_material_canonical_state(db, test_material.id)
    beat = CoursePackage.from_dict(state.package_json).modules[0].skeleton.beats[0]

    assert result["operation"] == "enable_auto_beat_visual_asset"
    assert beat.visual_asset_state == "auto_eligible"
    assert beat.visual_assets[0].document_image_asset_id == str(image.id)
    assert beat.visual_assets[0].selection_mode == "auto"
