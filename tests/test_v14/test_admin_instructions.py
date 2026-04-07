"""Tests for V17 C1: AdminInstructions data model."""

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.cli.commands import _build_course_config
from vopa.v14.models.admin import AdminInstructions
from vopa.v14.models.ckb import Entity, EntitySource
from vopa.v14.models.config import CourseConfig


def test_admin_instructions_serialization_round_trip() -> None:
    instructions = AdminInstructions(
        force_include_entities=["HACCP"],
        force_exclude_entities=["ISO 22000"],
        bloom_overrides={"HACCP": "apply"},
        module_assignments={"HACCP": 1},
        max_modules_override=4,
        duration_override=35,
        custom_profile={"entities_per_module": 5, "beat_sequence": ["teach"]},
        regeneration_contract={"regeneration_scope": "beats_subset", "target_beat_indices": [0, 1]},
        notes="reviewed",
    )

    payload = instructions.to_dict()
    restored = AdminInstructions.from_dict(payload)

    assert restored == instructions


def test_from_dict_with_all_fields() -> None:
    payload = {
        "force_include_entities": ["A"],
        "force_exclude_entities": ["B"],
        "bloom_overrides": {"A": "remember"},
        "module_assignments": {"A": 0},
        "max_modules_override": 3,
        "duration_override": 20,
        "custom_profile": {"depth": "minimal"},
        "regeneration_contract": {"regeneration_scope": "full_module"},
        "notes": "note",
    }
    instructions = AdminInstructions.from_dict(payload)

    assert instructions.force_include_entities == ["A"]
    assert instructions.force_exclude_entities == ["B"]
    assert instructions.bloom_overrides["A"] == "remember"
    assert instructions.module_assignments["A"] == 0
    assert instructions.max_modules_override == 3
    assert instructions.duration_override == 20
    assert instructions.custom_profile == {"depth": "minimal"}
    assert instructions.regeneration_contract == {"regeneration_scope": "full_module"}
    assert instructions.notes == "note"


def test_is_empty_on_default() -> None:
    assert AdminInstructions().is_empty() is True


def test_validate_finds_missing_entities_and_invalid_bloom() -> None:
    ckb = CompanyKnowledgeBase()
    ckb.add_entity(
        Entity(
            canonical_name="Present Entity",
            entity_type="concept",
            definition="",
            sources=[EntitySource(document_id="doc-1")],
        )
    )

    instructions = AdminInstructions(
        force_include_entities=["Missing Entity"],
        bloom_overrides={"Present Entity": "invalid-bloom"},
        module_assignments={"Missing Entity": -1},
        max_modules_override=0,
        duration_override=0,
    )

    warnings = instructions.validate(ckb)

    assert any("force_include entity not found" in w for w in warnings)
    assert any("Invalid bloom level" in w for w in warnings)
    assert any("Invalid module index" in w for w in warnings)
    assert any("max_modules_override" in w for w in warnings)
    assert any("duration_override" in w for w in warnings)


def test_backward_compat_string_wrapped_to_notes() -> None:
    config = _build_course_config(
        {
            "title": "Test",
            "scope": {"source_documents": [{"document_id": "doc-1"}]},
            "admin_instructions": "Focus on key procedures",
        }
    )

    assert isinstance(config.admin_instructions, AdminInstructions)
    assert config.admin_instructions.notes == "Focus on key procedures"


def test_course_config_accepts_admin_instructions_object() -> None:
    instructions = AdminInstructions(force_include_entities=["HACCP"])
    config = CourseConfig(admin_instructions=instructions)

    assert isinstance(config.admin_instructions, AdminInstructions)
    assert config.admin_instructions.force_include_entities == ["HACCP"]
