"""Tests for V17 C2: AdminCompiler behavior and pipeline integration."""

from __future__ import annotations

import logging

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.generation.admin_compiler import AdminCompiler
from vopa.v14.generation.pipeline import CourseGenerationPipeline
from vopa.v14.models.admin import AdminInstructions
from vopa.v14.models.blueprint import (
    CourseArc,
    CourseBlueprint,
    ModuleBlueprint,
    ObjectiveBlueprint,
    ResolvedScope,
)
from vopa.v14.models.ckb import Entity, EntitySource
from vopa.v14.models.config import Audience, CourseConfig, Scope, ScopeDocument, Structure
from vopa.v14.models.enums import BloomLevel, DocumentPriority, Seniority


def _build_ckb_with_entities() -> tuple[CompanyKnowledgeBase, str, Entity, Entity, Entity]:
    ckb = CompanyKnowledgeBase()
    doc = ckb.register_document(filename="doc.md", title="Doc")

    e1 = ckb.add_entity(
        Entity(
            id="e1",
            canonical_name="HACCP",
            entity_type="concept",
            definition="HACCP definition",
            sources=[EntitySource(document_id=doc.id)],
        )
    )
    e2 = ckb.add_entity(
        Entity(
            id="e2",
            canonical_name="ISO 22000",
            entity_type="concept",
            definition="ISO definition",
            sources=[EntitySource(document_id=doc.id)],
        )
    )
    e3 = ckb.add_entity(
        Entity(
            id="e3",
            canonical_name="Audit Interno",
            entity_type="concept",
            definition="Audit definition",
            sources=[EntitySource(document_id=doc.id)],
        )
    )
    return ckb, doc.id, e1, e2, e3


def _make_scope(e1: Entity, e2: Entity) -> ResolvedScope:
    return ResolvedScope(
        included_entity_ids=[e1.id],
        excluded_entity_ids=[],
        context_entity_ids=[],
        prerequisite_entity_ids=[e2.id],
    )


def _make_blueprint(e1: Entity, e2: Entity, e3: Entity) -> CourseBlueprint:
    return CourseBlueprint(
        course_config_id="cfg-1",
        resolved_scope=ResolvedScope(included_entity_ids=[e1.id, e2.id, e3.id]),
        estimated_duration_minutes=30,
        modules=[
            ModuleBlueprint(
                id="m1",
                sequence_order=1,
                title="Modulo 1",
                entity_ids=[e1.id, e2.id],
                objectives=[
                    ObjectiveBlueprint(statement="Obj 1", bloom_level=BloomLevel.UNDERSTAND)
                ],
                estimated_duration_minutes=10,
            ),
            ModuleBlueprint(
                id="m2",
                sequence_order=2,
                title="Modulo 2",
                entity_ids=[e3.id],
                objectives=[
                    ObjectiveBlueprint(statement="Obj 2", bloom_level=BloomLevel.UNDERSTAND)
                ],
                estimated_duration_minutes=20,
            ),
        ],
        course_arc=CourseArc(opening_hook="x", course_goal="y", closing_message="z"),
    )


def _make_config(doc_id: str, instructions: AdminInstructions | str = "") -> CourseConfig:
    return CourseConfig(
        title="Admin Compiler Test",
        audience=Audience(role="learner", seniority=Seniority.ENTRY),
        scope=Scope(
            source_documents=[
                ScopeDocument(document_id=doc_id, priority=DocumentPriority.PRIMARY)
            ]
        ),
        structure=Structure(max_modules=3, target_duration_minutes=30),
        admin_instructions=instructions,
    )


def test_force_include_adds_entity_to_scope() -> None:
    ckb, _, e1, e2, _ = _build_ckb_with_entities()
    compiler = AdminCompiler(ckb)
    scope = _make_scope(e1, e2)

    updated = compiler.apply_to_scope(
        AdminInstructions(force_include_entities=[e2.canonical_name]),
        scope,
    )

    assert e2.id in updated.included_entity_ids


def test_force_exclude_removes_entity_from_scope() -> None:
    ckb, _, e1, e2, _ = _build_ckb_with_entities()
    compiler = AdminCompiler(ckb)
    scope = ResolvedScope(included_entity_ids=[e1.id, e2.id], excluded_entity_ids=[])

    updated = compiler.apply_to_scope(
        AdminInstructions(force_exclude_entities=[e2.canonical_name]),
        scope,
    )

    assert e2.id not in updated.included_entity_ids
    assert e2.id in updated.excluded_entity_ids


def test_missing_entity_logs_warning_without_crash(caplog) -> None:
    ckb, _, e1, e2, _ = _build_ckb_with_entities()
    compiler = AdminCompiler(ckb)

    caplog.set_level(logging.WARNING)
    scope = _make_scope(e1, e2)
    compiler.apply_to_scope(
        AdminInstructions(force_include_entities=["Missing Entity"]),
        scope,
    )

    assert "entity not found" in caplog.text


def test_bloom_overrides_modify_entities() -> None:
    ckb, _, e1, _, _ = _build_ckb_with_entities()
    compiler = AdminCompiler(ckb)

    compiler.apply_bloom_overrides(
        AdminInstructions(bloom_overrides={e1.canonical_name: "apply"})
    )

    assert getattr(ckb.get_entity(e1.id), "bloom_level", None) == "apply"


def test_max_modules_override_truncates_blueprint() -> None:
    ckb, _, e1, e2, e3 = _build_ckb_with_entities()
    compiler = AdminCompiler(ckb)
    blueprint = _make_blueprint(e1, e2, e3)

    updated = compiler.apply_to_blueprint(
        AdminInstructions(max_modules_override=1),
        blueprint,
    )

    assert len(updated.modules) == 1


def test_module_assignments_move_entities() -> None:
    ckb, _, e1, e2, e3 = _build_ckb_with_entities()
    compiler = AdminCompiler(ckb)
    blueprint = _make_blueprint(e1, e2, e3)

    updated = compiler.apply_to_blueprint(
        AdminInstructions(module_assignments={e2.canonical_name: 1}),
        blueprint,
    )

    assert e2.id not in updated.modules[0].entity_ids
    assert e2.id in updated.modules[1].entity_ids


def test_duration_override_scales_module_durations() -> None:
    ckb, _, e1, e2, e3 = _build_ckb_with_entities()
    compiler = AdminCompiler(ckb)
    blueprint = _make_blueprint(e1, e2, e3)

    updated = compiler.apply_to_blueprint(
        AdminInstructions(duration_override=60),
        blueprint,
    )

    assert updated.estimated_duration_minutes == 60
    assert sum(m.estimated_duration_minutes for m in updated.modules) == 60


def test_no_overrides_is_effectively_noop() -> None:
    ckb, _, e1, e2, e3 = _build_ckb_with_entities()
    compiler = AdminCompiler(ckb)
    blueprint = _make_blueprint(e1, e2, e3)

    updated = compiler.apply_to_blueprint(AdminInstructions(), blueprint)

    assert [m.entity_ids for m in updated.modules] == [m.entity_ids for m in blueprint.modules]
    assert updated.estimated_duration_minutes == blueprint.estimated_duration_minutes


def test_blueprint_amendments_log_is_populated() -> None:
    ckb, _, e1, e2, e3 = _build_ckb_with_entities()
    compiler = AdminCompiler(ckb)
    blueprint = _make_blueprint(e1, e2, e3)

    updated = compiler.apply_to_blueprint(
        AdminInstructions(
            module_assignments={e2.canonical_name: 1},
            max_modules_override=1,
            duration_override=20,
        ),
        blueprint,
    )

    amendments = getattr(updated, "amendments", [])
    assert len(amendments) >= 1


def test_pipeline_integration_applies_admin_scope_and_bloom_overrides() -> None:
    ckb, doc_id, e1, e2, _ = _build_ckb_with_entities()

    instructions = AdminInstructions(
        force_exclude_entities=[e2.canonical_name],
        bloom_overrides={e1.canonical_name: "apply"},
    )
    config = _make_config(doc_id, instructions)

    pipeline = CourseGenerationPipeline(ckb=ckb)
    blueprint = pipeline.generate_blueprint(config)

    all_entity_ids = {eid for module in blueprint.modules for eid in module.entity_ids}
    assert e2.id not in all_entity_ids
    assert getattr(ckb.get_entity(e1.id), "bloom_level", None) == "apply"
