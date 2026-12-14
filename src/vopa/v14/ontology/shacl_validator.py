"""SHACL validator for ontology triples.

This module wraps pyshacl to validate RDF graphs against SHACL shapes.
Provides integration with the WS5 ontology validation pipeline.
"""

import logging
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from rdflib import RDF, Graph

try:
    import pyshacl
    _PYSHACL_AVAILABLE = True
except ImportError:  # pragma: no cover
    pyshacl = None  # type: ignore[assignment]
    _PYSHACL_AVAILABLE = False

try:
    from rdflib import SH
except ImportError:
    # Fallback for older rdflib versions
    from rdflib import Namespace
    SH = Namespace("http://www.w3.org/ns/shacl#")

logger = logging.getLogger(__name__)


class ValidationSeverity(str, Enum):
    """SHACL validation severity levels."""

    VIOLATION = "violation"  # Blocking error
    WARNING = "warning"  # Non-blocking warning
    INFO = "info"  # Informational


@dataclass
class ValidationResult:
    """Result of SHACL validation."""

    conforms: bool  # True if graph conforms to shapes
    violations: list[dict[str, Any]]  # List of violation details
    warnings: list[dict[str, Any]]  # List of warning details
    validation_text: str  # Human-readable validation report


class SHACLValidator:
    """Validates RDF graphs against SHACL shapes."""

    def __init__(self, shapes_path: Path | None = None) -> None:
        """Initialize SHACL validator.

        Args:
            shapes_path: Path to SHACL shapes TTL file. If None, uses default.
        """
        if shapes_path is None:
            # Default to WS5 SHACL shapes
            ontology_dir = Path(__file__).parent
            shapes_path = ontology_dir / "shacl_shapes.ttl"

        self.shapes_path = shapes_path
        self.shapes_graph = self._load_shapes()

    def _load_shapes(self) -> Graph:
        """Load SHACL shapes from TTL file."""
        if not self.shapes_path.exists():
            raise FileNotFoundError(f"SHACL shapes file not found: {self.shapes_path}")

        graph = Graph()
        graph.parse(str(self.shapes_path), format="turtle")
        logger.info(f"Loaded SHACL shapes from {self.shapes_path}")
        return graph

    def validate(self, data_graph: Graph) -> ValidationResult:
        """Validate an RDF graph against SHACL shapes.

        Args:
            data_graph: RDF graph to validate.

        Returns:
            ValidationResult with conformance status and violation details.
        """
        # Run pyshacl validation
        if not _PYSHACL_AVAILABLE:
            raise RuntimeError(
                "pyshacl is not installed. Install it with: pip install pyshacl"
            )
        conforms, results_graph, results_text = pyshacl.validate(
            data_graph=data_graph,
            shacl_graph=self.shapes_graph,
            inference="rdfs",  # Use RDFS inference
            abort_on_first=False,  # Check all violations
            allow_warnings=True,
        )

        # Parse results
        violations = self._parse_violations(results_graph, ValidationSeverity.VIOLATION)
        warnings = self._parse_violations(results_graph, ValidationSeverity.WARNING)

        logger.info(
            f"SHACL validation: conforms={conforms}, "
            f"violations={len(violations)}, warnings={len(warnings)}"
        )

        return ValidationResult(
            conforms=conforms,
            violations=violations,
            warnings=warnings,
            validation_text=results_text,
        )

    def _parse_violations(
        self, results_graph: Graph, severity: ValidationSeverity
    ) -> list[dict[str, Any]]:
        """Parse violation details from SHACL results graph.

        Args:
            results_graph: SHACL validation results graph.
            severity: Severity level to filter by.

        Returns:
            List of violation details.
        """
        violations: list[dict[str, Any]] = []

        # Map severity to SHACL severity URIs
        severity_map = {
            ValidationSeverity.VIOLATION: SH.Violation,
            ValidationSeverity.WARNING: SH.Warning,
            ValidationSeverity.INFO: SH.Info,
        }
        target_severity = severity_map.get(severity)

        # Find all ValidationResult nodes by type
        for result_node in results_graph.subjects(predicate=RDF.type, object=SH.ValidationResult):
            # Check severity matches
            result_severity = None
            for _, _, sev in results_graph.triples((result_node, SH.resultSeverity, None)):
                result_severity = sev
                break

            if target_severity and result_severity != target_severity:
                continue

            # Extract violation details
            message = ""
            focus_node = ""
            result_path = ""

            for _, _, msg in results_graph.triples((result_node, SH.resultMessage, None)):
                message = str(msg)
                break

            for _, _, fn in results_graph.triples((result_node, SH.focusNode, None)):
                focus_node = str(fn)
                break

            for _, _, rp in results_graph.triples((result_node, SH.resultPath, None)):
                result_path = str(rp)
                break

            violation = {
                "severity": severity.value,
                "focus_node": focus_node,
                "result_path": result_path,
                "message": message or "SHACL validation failed",
            }
            violations.append(violation)

        return violations


def validate_graph(data_graph: Graph, shapes_path: Path | None = None) -> ValidationResult:
    """Convenience function to validate a graph.

    Args:
        data_graph: RDF graph to validate.
        shapes_path: Optional path to SHACL shapes file.

    Returns:
        ValidationResult.
    """
    validator = SHACLValidator(shapes_path=shapes_path)
    return validator.validate(data_graph)
