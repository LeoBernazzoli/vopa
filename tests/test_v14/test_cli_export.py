"""Tests for V18 A3: CLI export command and generation service export."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.cli.commands import cmd_export, main
from vopa.v14.factory import create_ingestion_pipeline
from vopa.v14.models.config import Audience, CourseConfig, Scope, ScopeDocument, Structure
from vopa.v14.models.enums import (
    AssessmentStyle,
    BeatType,
    BloomLevel,
    DocumentPriority,
    Seniority,
)
from vopa.v14.models.runtime import (
    AssessmentQuestion,
    Beat,
    ContentPoint,
    ConversationSkeleton,
    CourseModule,
    CoursePackage,
    ModuleAssessment,
    ModuleObjective,
    RuntimeMetadata,
)
from vopa.v14.services.generation_service import GenerationService
from vopa.v14.storage.metadata import CKBMetadata
from vopa.v14.storage.sqlite_store import SQLiteCKBStore

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _make_test_package() -> CoursePackage:
    return CoursePackage(
        metadata=RuntimeMetadata(
            title="CLI Export Test",
            language="it",
            estimated_duration_minutes=8,
            total_modules=1,
        ),
        modules=[
            CourseModule(
                title="Modulo Test",
                estimated_duration_minutes=8,
                objectives=[
                    ModuleObjective(
                        statement="Comprendere i concetti base",
                        bloom_level=BloomLevel.UNDERSTAND,
                    )
                ],
                skeleton=ConversationSkeleton(
                    beats=[
                        Beat(
                            type=BeatType.TEACH,
                            topic="Panoramica",
                            content_points=[ContentPoint(point="Contenuto iniziale.")],
                        )
                    ]
                ),
                assessment=ModuleAssessment(
                    type=AssessmentStyle.QUIZ,
                    passing_score=0.7,
                    questions=[
                        AssessmentQuestion(
                            question_text="Domanda base?",
                            bloom_level=BloomLevel.REMEMBER,
                            evaluation={"correct_answer_key_points": ["chiave"]},
                        )
                    ],
                ),
            )
        ],
    )


def _make_store_with_ingested_ckb() -> tuple[SQLiteCKBStore, str, list[str]]:
    ckb = CompanyKnowledgeBase()
    ingestion = create_ingestion_pipeline(ckb=ckb)
    text = (FIXTURES_DIR / "doc_haccp.md").read_text(encoding="utf-8")
    doc = ingestion.ingest_text(text, title="HACCP")

    store = SQLiteCKBStore(":memory:")
    metadata = CKBMetadata.from_ckb(ckb, name="cli-export", source_filename="doc_haccp.md")
    ckb_id = store.save(ckb, metadata)
    return store, ckb_id, [doc.id]


def _make_config(doc_ids: list[str]) -> CourseConfig:
    return CourseConfig(
        title="CLI Generated Export",
        language="it",
        audience=Audience(role="operatore", seniority=Seniority.ENTRY),
        scope=Scope(
            source_documents=[
                ScopeDocument(document_id=doc_id, priority=DocumentPriority.PRIMARY)
                for doc_id in doc_ids
            ]
        ),
        structure=Structure(target_duration_minutes=20, max_modules=2),
    )


def test_export_subparser_exists(capsys) -> None:
    with patch("sys.argv", ["vopa", "export", "--help"]):
        with pytest.raises(SystemExit) as exc_info:
            main()
    assert exc_info.value.code == 0
    out = capsys.readouterr().out
    assert "--format" in out
    assert "--package" in out


def test_export_from_package_json(tmp_path: Path) -> None:
    import vopa.v14.rendering.markdown_exporter  # noqa: F401

    package = _make_test_package()
    package_path = tmp_path / "package.json"
    package_path.write_text(json.dumps(package.to_dict(), ensure_ascii=False), encoding="utf-8")

    output_path = tmp_path / "export.md"
    args = SimpleNamespace(
        package=str(package_path),
        ckb_id=None,
        config=None,
        format="markdown",
        output=str(output_path),
        db=None,
    )

    cmd_export(args)

    assert output_path.exists()
    content = output_path.read_text(encoding="utf-8")
    assert "CLI Export Test" in content
    assert "Modulo Test" in content


def test_export_service_method(tmp_path: Path) -> None:
    import vopa.v14.rendering.markdown_exporter  # noqa: F401

    store, ckb_id, doc_ids = _make_store_with_ingested_ckb()
    service = GenerationService(store=store)
    output_path = tmp_path / "service_export.md"

    result = service.export_from_stored(
        ckb_id=ckb_id,
        config=_make_config(doc_ids),
        format="markdown",
        output_path=str(output_path),
    )

    assert output_path.exists()
    assert result.format == "markdown"
    assert result.file_size_bytes > 0
    store.close()


def test_export_unknown_format(tmp_path: Path) -> None:
    package = _make_test_package()
    package_path = tmp_path / "package.json"
    package_path.write_text(json.dumps(package.to_dict(), ensure_ascii=False), encoding="utf-8")

    args = SimpleNamespace(
        package=str(package_path),
        ckb_id=None,
        config=None,
        format="invalid",
        output=str(tmp_path / "out.invalid"),
        db=None,
    )

    with pytest.raises(ValueError, match="Unknown export format"):
        cmd_export(args)
