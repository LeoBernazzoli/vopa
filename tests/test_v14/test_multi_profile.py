"""Tests for V17 D2: multi-profile generation from one blueprint."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import yaml

from vopa.v14.cli.commands import cmd_generate
from vopa.v14.factory import create_ingestion_service
from vopa.v14.models.config import Audience, CourseConfig, Scope, ScopeDocument, Structure
from vopa.v14.models.enums import DocumentPriority, Seniority
from vopa.v14.models.runtime import CoursePackage
from vopa.v14.services.generation_service import GenerationService
from vopa.v14.storage.sqlite_store import SQLiteCKBStore

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _ingested_store_with_ckb() -> tuple[SQLiteCKBStore, str, list[str]]:
    store = SQLiteCKBStore(":memory:")
    ingest_service = create_ingestion_service(store=store, normalize_entities=False)
    ckb_id = ingest_service.ingest_and_save(
        str(FIXTURES_DIR / "doc_haccp.md"), name="multi-profile"
    )
    ckb, _ = store.load(ckb_id)
    doc_ids = list(ckb.documents.keys())
    return store, ckb_id, doc_ids


def _config(doc_ids: list[str]) -> CourseConfig:
    return CourseConfig(
        title="Multi Profile Test",
        audience=Audience(role="studente", seniority=Seniority.ENTRY),
        scope=Scope(
            source_documents=[
                ScopeDocument(document_id=doc_id, priority=DocumentPriority.PRIMARY)
                for doc_id in doc_ids
            ]
        ),
        structure=Structure(max_modules=3, target_duration_minutes=20),
        output_format="full_course",
    )


def _config_yaml(path: Path, doc_ids: list[str]) -> Path:
    payload = {
        "title": "Multi Profile CLI",
        "scope": {
            "source_documents": [
                {"document_id": doc_id, "priority": "primary"} for doc_id in doc_ids
            ]
        },
        "structure": {"max_modules": 3, "target_duration_minutes": 20},
        "output_format": "full_course",
    }
    cfg_path = path / "config.yaml"
    cfg_path.write_text(yaml.safe_dump(payload), encoding="utf-8")
    return cfg_path


def test_generate_variants_returns_multiple_packages() -> None:
    store, ckb_id, doc_ids = _ingested_store_with_ckb()
    service = GenerationService(store=store)

    variants = service.generate_variants(
        ckb_id,
        _config(doc_ids),
        profiles=["full_course", "summary"],
    )

    assert set(variants.keys()) == {"full_course", "summary"}
    assert variants["full_course"].output_format == "full_course"
    assert variants["summary"].output_format == "summary"
    store.close()


def test_invalid_profile_logs_warning_and_continues(caplog) -> None:
    store, ckb_id, doc_ids = _ingested_store_with_ckb()
    service = GenerationService(store=store)

    caplog.set_level("WARNING")
    variants = service.generate_variants(
        ckb_id,
        _config(doc_ids),
        profiles=["full_course", "invalid_profile"],
    )

    assert "invalid_profile" not in variants
    assert "full_course" in variants
    assert "Variant generation failed" in caplog.text
    store.close()


def test_single_profile_is_backward_compatible() -> None:
    store, ckb_id, doc_ids = _ingested_store_with_ckb()
    service = GenerationService(store=store)

    one = service.generate_variants(ckb_id, _config(doc_ids), profiles=["full_course"])
    direct = service.generate_from_stored(ckb_id, _config(doc_ids))

    assert one["full_course"].output_format == direct.output_format
    assert len(one["full_course"].modules) == len(direct.modules)
    store.close()


def test_generate_variants_builds_blueprint_once() -> None:
    store, ckb_id, doc_ids = _ingested_store_with_ckb()
    service = GenerationService(store=store)

    fake_pipeline = MagicMock()
    fake_pipeline.generate_blueprint.return_value = object()

    def _mk_package(cfg, blueprint):
        return CoursePackage(output_format=cfg.output_format)

    fake_pipeline.generate_package.side_effect = _mk_package

    with patch("vopa.v14.factory.create_generation_pipeline", return_value=fake_pipeline):
        variants = service.generate_variants(
            ckb_id,
            _config(doc_ids),
            profiles=["full_course", "summary", "exercises_only"],
        )

    assert set(variants.keys()) == {"full_course", "summary", "exercises_only"}
    fake_pipeline.generate_blueprint.assert_called_once()
    assert fake_pipeline.generate_package.call_count == 3
    store.close()


def test_cli_generate_profiles_saves_multiple_files(tmp_path, monkeypatch) -> None:
    store, _, doc_ids = _ingested_store_with_ckb()
    cfg_path = _config_yaml(tmp_path, doc_ids)

    args = SimpleNamespace(
        db=None,
        ckb_id="multi-profile",
        config=str(cfg_path),
        output=None,
        blueprint_only=False,
        blueprint=None,
        profiles="full_course,summary",
    )

    monkeypatch.chdir(tmp_path)
    with (
        patch("vopa.v14.cli.commands._get_store", return_value=store),
        patch.object(store, "close"),
    ):
        cmd_generate(args)

    assert (tmp_path / "multi-profile_full_course.json").exists()
    assert (tmp_path / "multi-profile_summary.json").exists()
