"""Export protocol abstractions for package renderers (SCORM, slides, markdown)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from vopa.v14.models.runtime import CoursePackage


@dataclass
class ExportResult:
    """Result of an export operation."""

    format: str
    output_path: str
    file_size_bytes: int
    metadata: dict = field(default_factory=dict)


class ExporterProtocol(ABC):
    """Interface for all course exporters."""

    @property
    @abstractmethod
    def format_name(self) -> str:
        """Return format identifier (e.g. markdown/scorm/slides)."""

    @abstractmethod
    def export(self, package: CoursePackage, output_path: str, **options) -> ExportResult:
        """Export CoursePackage to a format-specific artifact."""

    def supported_options(self) -> dict[str, str]:
        """Return supported export options: option_name -> description."""
        return {}
