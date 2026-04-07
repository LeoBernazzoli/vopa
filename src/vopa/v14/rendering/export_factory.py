"""Factory/registry for exporters."""

from __future__ import annotations

from vopa.v14.rendering.export_protocol import ExporterProtocol


_EXPORTER_REGISTRY: dict[str, type[ExporterProtocol]] = {}


def register_exporter(format_name: str, exporter_class: type[ExporterProtocol]) -> None:
    """Register exporter class for a format."""
    key = (format_name or "").strip().lower()
    if not key:
        raise ValueError("format_name must be non-empty")
    if key in _EXPORTER_REGISTRY:
        raise ValueError(f"Exporter already registered for format '{key}'")
    _EXPORTER_REGISTRY[key] = exporter_class


def _ensure_exporters_loaded() -> None:
    """Import exporter modules so they self-register."""
    if _EXPORTER_REGISTRY:
        return
    # Each module calls register_exporter() at import time.
    import importlib
    for mod_name in (
        "vopa.v14.rendering.markdown_exporter",
        "vopa.v14.rendering.scorm_exporter",
        "vopa.v14.rendering.slide_exporter",
    ):
        try:
            importlib.import_module(mod_name)
        except Exception:
            pass


def get_exporter(format_name: str, **kwargs) -> ExporterProtocol:
    """Instantiate exporter for a format."""
    _ensure_exporters_loaded()
    key = (format_name or "").strip().lower()
    exporter_class = _EXPORTER_REGISTRY.get(key)
    if exporter_class is None:
        raise ValueError(
            f"Unknown export format '{format_name}'. Registered: {sorted(_EXPORTER_REGISTRY.keys())}"
        )
    return exporter_class(**kwargs)


def list_formats() -> list[str]:
    """List registered format names."""
    return sorted(_EXPORTER_REGISTRY.keys())
