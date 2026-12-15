"""Tests for V17 C3: blueprint approval workflow."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import yaml

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.cli.commands import cmd_generate
from vopa.v14.generation.pipeline import CourseGenerationPipeline, QualityGateError
from vopa.v14.models.blueprint import CourseBlueprint
from vopa.v14.models.ckb import Entity, EntitySource
from vopa.v14.models.config import Audience, CourseConfig, Scope, ScopeDocument, Structure
from vopa.v14.models.enums import BlueprintStatus, DocumentPriority, Seniority
from vopa.v14.storage.metadata import CKBMetadata
from vopa.v14.storage.sqlite_store import SQLiteCKBStore


def _make_pipeline_and_config() -> tuple[CourseGenerationPipeline, CourseConfig]:
    ckb = CompanyKnowledgeBase()
    doc = ckb.register_document(filename="doc.md", title="Doc")
    ckb.add_entity(
        Entity(
            canonical_name="HACCP",
            entity_type="concept",
            definition="Sistema HACCP",
            sources=[EntitySource(document_id=doc.id)],
        )
    )

    config = CourseConfig(
        title="Blueprint Approval Test",
        audience=Audience(role="learner", seniority=Seniority.ENTRY),
        scope=Scope(
            source_documents=[ScopeDocument(document_id=doc.id, priority=DocumentPriority.PRIMARY)]
        ),
        structure=Structure(max_modules=2, target_duration_minutes=20),
    )

    pipeline = CourseGenerationPipeline(ckb=ckb)
    return pipeline, config


def test_blueprint_approve_sets_fields() -> None:
    bp = CourseBlueprint()
    bp.approve(by="admin")

    assert bp.status == BlueprintStatus.APPROVED
    assert bp.approved_by == "admin"
    assert bp.approved_at is not None


def test_blueprint_add_amendment_logs_entry() -> None:
    bp = CourseBlueprint()
    bp.add_amendment("truncate_modules", {"max": 3})

    assert len(bp.amendments) == 1
    assert bp.amendments[0]["action"] == "truncate_modules"


def test_generate_package_auto_approves_draft_blueprint() -> None:
    pipeline, config = _make_pipeline_and_config()
    blueprint = pipeline.generate_blueprint(config)

    assert blueprint.status == BlueprintStatus.DRAFT
    package = pipeline.generate_package(config, blueprint)

    assert blueprint.status == BlueprintStatus.APPROVED
    assert len(package.modules) > 0


def test_blueprint_serialization_round_trip_with_amendments() -> None:
    bp = CourseBlueprint(course_config_id="cfg-1")
    bp.add_amendment("apply_admin", {"note": "ok"})
    bp.approve(by="reviewer")

    payload = bp.to_dict()
    restored = CourseBlueprint.from_dict(payload)

    assert restored.status == BlueprintStatus.APPROVED
    assert restored.approved_by == "reviewer"
    assert len(restored.amendments) == 1


def test_generate_package_rejected_blueprint_raises() -> None:
    pipeline, config = _make_pipeline_and_config()
    blueprint = pipeline.generate_blueprint(config)
    blueprint.status = BlueprintStatus.REJECTED

    with pytest.raises(ValueError, match="rejected"):
        pipeline.generate_package(config, blueprint)


def test_cli_blueprint_only_and_blueprint_input(tmp_path: Path) -> None:
    ckb = CompanyKnowledgeBase()
    doc = ckb.register_document(filename="doc.md", title="Doc")
    ckb.add_entity(
        Entity(
            canonical_name="HACCP",
            entity_type="concept",
            definition="Sistema HACCP",
            sources=[EntitySource(document_id=doc.id)],
        )
    )

    store = SQLiteCKBStore(":memory:")
    store.save(
        ckb,
        CKBMetadata.from_ckb(ckb, name="bp-cli", source_filename="doc.md"),
    )

    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "title": "Blueprint CLI",
                "scope": {
                    "source_documents": [
                        {"document_id": doc.id, "priority": "primary"},
                    ]
                },
                "structure": {"max_modules": 2, "target_duration_minutes": 20},
            }
        ),
        encoding="utf-8",
    )

    blueprint_output = tmp_path / "blueprint.json"
    args_bp = SimpleNamespace(
        db=None,
        ckb_id="bp-cli",
        config=str(config_path),
        output=str(blueprint_output),
        blueprint_only=True,
        blueprint=None,
        profiles="",
    )

    with (
        patch("vopa.v14.cli.commands._get_store", return_value=store),
        patch.object(store, "close"),
    ):
        cmd_generate(args_bp)

    assert blueprint_output.exists()
    bp_payload = json.loads(blueprint_output.read_text(encoding="utf-8"))
    assert "modules" in bp_payload

    package_output = tmp_path / "package_from_blueprint.json"
    args_pkg = SimpleNamespace(
        db=None,
        ckb_id="bp-cli",
        config=str(config_path),
        output=str(package_output),
        blueprint_only=False,
        blueprint=str(blueprint_output),
        profiles="",
    )

    with (
        patch("vopa.v14.cli.commands._get_store", return_value=store),
        patch.object(store, "close"),
    ):
        # Template fallback (no LLM) generates placeholder content which
        # the quality gate now correctly flags as requiring human review.
        with pytest.raises(QualityGateError, match="placeholder content"):
            cmd_generate(args_pkg)
