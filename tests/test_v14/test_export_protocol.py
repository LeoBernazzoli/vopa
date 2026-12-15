"""Tests for V18 A1: export protocol and factory registry."""

import pytest

from vopa.v14.rendering.export_factory import (
    _EXPORTER_REGISTRY,
    get_exporter,
    list_formats,
    register_exporter,
)
from vopa.v14.rendering.export_protocol import ExporterProtocol, ExportResult


class _MockExporter(ExporterProtocol):
    @property
    def format_name(self) -> str:
        return "mock"

    def export(self, package, output_path: str, **options) -> ExportResult:
        return ExportResult(
            format=self.format_name,
            output_path=output_path,
            file_size_bytes=123,
            metadata={"ok": True},
        )


class _AltMockExporter(_MockExporter):
    pass


@pytest.fixture(autouse=True)
def _restore_registry():
    snapshot = dict(_EXPORTER_REGISTRY)
    yield
    _EXPORTER_REGISTRY.clear()
    _EXPORTER_REGISTRY.update(snapshot)


def test_export_result_creation() -> None:
    result = ExportResult(
        format="markdown",
        output_path="/tmp/test.md",
        file_size_bytes=456,
        metadata={"n_modules": 2},
    )
    assert result.format == "markdown"
    assert result.output_path.endswith("test.md")
    assert result.file_size_bytes == 456
    assert result.metadata["n_modules"] == 2


def test_exporter_protocol_concrete_subclass() -> None:
    exporter = _MockExporter()
    result = exporter.export(package=None, output_path="out.mock")
    assert exporter.format_name == "mock"
    assert result.format == "mock"
    assert result.file_size_bytes == 123


def test_register_and_get_exporter_round_trip() -> None:
    _EXPORTER_REGISTRY.clear()
    register_exporter("mock", _MockExporter)
    exporter = get_exporter("mock")
    assert isinstance(exporter, _MockExporter)


def test_get_exporter_unknown_format_raises() -> None:
    _EXPORTER_REGISTRY.clear()
    try:
        get_exporter("missing")
    except ValueError as exc:
        assert "Unknown export format" in str(exc)
    else:
        raise AssertionError("Expected ValueError for unknown format")


def test_list_formats_returns_registered_formats() -> None:
    _EXPORTER_REGISTRY.clear()
    register_exporter("mock", _MockExporter)
    register_exporter("alt", _AltMockExporter)
    assert list_formats() == ["alt", "mock"]
