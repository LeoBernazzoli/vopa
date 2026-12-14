"""Tests for VOPA CLI commands."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.cli.commands import (
    cmd_delete,
    cmd_generate,
    cmd_ingest,
    cmd_inspect,
    cmd_list,
    cmd_run,
    main,
)
from vopa.v14.models.ckb import (
    Chunk,
    Document,
    Entity,
    EntitySource,
    EntityTypeDefinition,
    Relation,
)
from vopa.v14.models.enums import DocumentStatus, RelationType
from vopa.v14.storage.metadata import CKBMetadata
from vopa.v14.storage.sqlite_store import SQLiteCKBStore

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _make_store_with_ckb(name=None):
    """Create an in-memory store with one CKB saved."""
    store = SQLiteCKBStore(":memory:")
    ckb = CompanyKnowledgeBase()

    doc = Document(id="doc-1", filename="test.pdf", status=DocumentStatus.INDEXED)
    ckb.documents[doc.id] = doc
    ckb._doc_entity_index[doc.id] = []

    ckb.entity_type_definitions = [
        EntityTypeDefinition(name="concept", bloom_default="understand", base_type="concept"),
    ]

    e1 = Entity(
        id="ent-1",
        canonical_name="Test Entity",
        entity_type="concept",
        definition="A test",
        confidence=0.9,
        sources=[EntitySource(document_id="doc-1")],
    )
    ckb.add_entity(e1)

    r1 = Relation(
        id="rel-1",
        source_entity_id="ent-1",
        target_entity_id="ent-1",
        relation_type=RelationType.RELATED_TO,
    )
    ckb.add_relation(r1)

    c1 = Chunk(id="chk-1", document_id="doc-1", content="Test chunk content", entity_ids=["ent-1"])
    ckb.add_chunk(c1)

    meta = CKBMetadata.from_ckb(ckb, name=name, source_filename="test.pdf")
    ckb_id = store.save(ckb, meta)
    return store, ckb_id, ckb


def _write_config(tmp_path: Path, doc_ids: list[str]) -> Path:
    cfg = {
        "title": "CLI Test Course",
        "language": "it",
        "audience": {
            "role": "studente",
            "seniority": "entry",
        },
        "scope": {
            "source_documents": [
                {"document_id": doc_id, "priority": "primary"} for doc_id in doc_ids
            ],
        },
        "structure": {
            "target_duration_minutes": 20,
            "max_modules": 3,
            "difficulty": "base",
            "max_bloom_level": "analyze",
            "module_format": {
                "include_hook": True,
                "include_practice": True,
                "include_recap": True,
                "check_frequency": "per_module",
            },
        },
        "assessment": {
            "passing_score": 0.7,
            "assessment_style": "mixed",
        },
        "output_format": "full_course",
    }
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    return path


class TestCmdList:
    def test_list_empty(self, capsys):
        store = SQLiteCKBStore(":memory:")
        args = type("Args", (), {"db": None, "verbose": False})()

        with patch("vopa.v14.cli.commands._get_store", return_value=store):
            cmd_list(args)

        out = capsys.readouterr().out
        assert "No CKBs saved" in out

    def test_list_with_entries(self, capsys):
        store, ckb_id, _ = _make_store_with_ckb(name="my-ckb")
        args = type("Args", (), {"db": None, "verbose": False})()

        with patch("vopa.v14.cli.commands._get_store", return_value=store):
            cmd_list(args)

        out = capsys.readouterr().out
        assert ckb_id in out
        assert "my-ckb" in out
        assert "test.pdf" in out
        assert "Total: 1" in out

    def test_list_verbose(self, capsys):
        store, _, _ = _make_store_with_ckb()
        args = type("Args", (), {"db": None, "verbose": True})()

        with patch("vopa.v14.cli.commands._get_store", return_value=store):
            cmd_list(args)

        out = capsys.readouterr().out
        assert "concept:" in out


class TestCmdInspect:
    def test_inspect(self, capsys):
        store, ckb_id, _ = _make_store_with_ckb(name="inspect-me")
        args = type("Args", (), {"db": None, "ckb_id": ckb_id})()

        with patch("vopa.v14.cli.commands._get_store", return_value=store):
            cmd_inspect(args)

        out = capsys.readouterr().out
        assert ckb_id in out
        assert "Entities: 1" in out
        assert "Relations: 1" in out
        assert "Test Entity" in out

    def test_inspect_not_found(self):
        store = SQLiteCKBStore(":memory:")
        args = type("Args", (), {"db": None, "ckb_id": "nonexistent"})()

        with patch("vopa.v14.cli.commands._get_store", return_value=store):
            with pytest.raises(KeyError):
                cmd_inspect(args)


class TestCmdDelete:
    def test_delete_force(self, capsys):
        store, ckb_id, _ = _make_store_with_ckb()
        args = type("Args", (), {"db": None, "ckb_id": ckb_id, "force": True})()

        # Patch close to prevent the command from closing our in-memory store
        with (
            patch("vopa.v14.cli.commands._get_store", return_value=store),
            patch.object(store, "close"),
        ):
            cmd_delete(args)

        out = capsys.readouterr().out
        assert "Deleted" in out
        assert not store.exists(ckb_id)

    def test_delete_not_found(self, capsys):
        store = SQLiteCKBStore(":memory:")
        args = type("Args", (), {"db": None, "ckb_id": "nope", "force": True})()

        with patch("vopa.v14.cli.commands._get_store", return_value=store):
            cmd_delete(args)

        out = capsys.readouterr().out
        assert "not found" in out


class TestMainParser:
    def test_no_command_shows_help(self, capsys):
        with patch("sys.argv", ["vopa"]):
            with pytest.raises(SystemExit) as exc_info:
                main()
            assert exc_info.value.code == 1

    def test_list_command_parses(self, capsys):
        store = SQLiteCKBStore(":memory:")
        with patch("sys.argv", ["vopa", "list"]):
            with patch("vopa.v14.cli.commands._get_store", return_value=store):
                main()
        out = capsys.readouterr().out
        assert "No CKBs saved" in out

    def test_help_flag(self):
        with patch("sys.argv", ["vopa", "--help"]):
            with pytest.raises(SystemExit) as exc_info:
                main()
            assert exc_info.value.code == 0


class TestCommandExecutionPaths:
    def test_cmd_ingest_executes(self, capsys):
        store = SQLiteCKBStore(":memory:")
        args = type(
            "Args",
            (),
            {
                "db": None,
                "pdf_path": str(FIXTURES_DIR / "doc_haccp.md"),
                "pages": None,
                "parser": None,
                "name": "cli-ingest",
                "model": None,
                "no_normalize": False,
                "ocr_backend": "mock",
            },
        )()

        with (
            patch("vopa.v14.cli.commands._get_store", return_value=store),
            patch.object(store, "close"),
        ):
            cmd_ingest(args)

        out = capsys.readouterr().out
        assert "CKB" in out
        entries = store.list()
        assert len(entries) == 1
        ckb, _ = store.load(entries[0].ckb_id)
        assert ckb.stats()["entities"] > 0

    def test_cmd_generate_executes(self, tmp_path, capsys):
        store, ckb_id, ckb = _make_store_with_ckb(name="cli-generate")
        config_path = _write_config(tmp_path, doc_ids=["doc-1"])
        output_path = tmp_path / "package.json"
        args = type(
            "Args",
            (),
            {
                "db": None,
                "ckb_id": "cli-generate",
                "config": str(config_path),
                "output": str(output_path),
            },
        )()

        with (
            patch("vopa.v14.cli.commands._get_store", return_value=store),
            patch.object(store, "close"),
        ):
            cmd_generate(args)

        out = capsys.readouterr().out
        assert "Package saved" in out
        assert output_path.exists()
        data = json.loads(output_path.read_text(encoding="utf-8"))
        assert "modules" in data
        assert len(data["modules"]) > 0

    def test_cmd_run_executes(self, tmp_path, capsys):
        config_path = _write_config(tmp_path, doc_ids=[])
        output_path = tmp_path / "run_package.json"
        args = type(
            "Args",
            (),
            {
                "pdf_path": str(FIXTURES_DIR / "doc_haccp.md"),
                "config": str(config_path),
                "pages": None,
                "parser": None,
                "ocr_backend": "mock",
                "model": None,
                "name": "run-test",
                "no_normalize": False,
                "skip_voice": True,
                "output": str(output_path),
                "verbose": False,
            },
        )()

        cmd_run(args)

        out = capsys.readouterr().out
        assert "Package saved" in out
        assert output_path.exists()
        data = json.loads(output_path.read_text(encoding="utf-8"))
        assert len(data["modules"]) > 0

    def test_cmd_ingest_missing_file(self):
        store = SQLiteCKBStore(":memory:")
        args = type(
            "Args",
            (),
            {
                "db": None,
                "pdf_path": "tests/test_v14/fixtures/does_not_exist.md",
                "pages": None,
                "parser": None,
                "name": "missing",
                "model": None,
                "no_normalize": False,
                "ocr_backend": "mock",
            },
        )()

        with (
            patch("vopa.v14.cli.commands._get_store", return_value=store),
            patch.object(store, "close"),
            pytest.raises(FileNotFoundError),
        ):
            cmd_ingest(args)

    def test_cmd_run_backward_compat(self, tmp_path):
        db_path = tmp_path / "compat.db"
        fixture = str(FIXTURES_DIR / "doc_haccp.md")

        ingest_args = type(
            "Args",
            (),
            {
                "db": str(db_path),
                "pdf_path": fixture,
                "pages": None,
                "parser": None,
                "name": "compat",
                "model": None,
                "no_normalize": False,
                "ocr_backend": "mock",
            },
        )()
        cmd_ingest(ingest_args)

        config_path = _write_config(tmp_path, doc_ids=[])
        separate_output = tmp_path / "separate.json"
        generate_args = type(
            "Args",
            (),
            {
                "db": str(db_path),
                "ckb_id": "compat",
                "config": str(config_path),
                "output": str(separate_output),
            },
        )()
        cmd_generate(generate_args)

        run_output = tmp_path / "run.json"
        run_args = type(
            "Args",
            (),
            {
                "pdf_path": fixture,
                "config": str(config_path),
                "pages": None,
                "parser": None,
                "ocr_backend": "mock",
                "model": None,
                "name": "compat-run",
                "no_normalize": False,
                "skip_voice": True,
                "output": str(run_output),
                "verbose": False,
            },
        )()
        cmd_run(run_args)

        separate_data = json.loads(separate_output.read_text(encoding="utf-8"))
        run_data = json.loads(run_output.read_text(encoding="utf-8"))
        assert len(separate_data["modules"]) > 0
        assert len(run_data["modules"]) > 0
        assert len(separate_data["modules"]) == len(run_data["modules"])
