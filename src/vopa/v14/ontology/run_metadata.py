"""
WS5 Phase 1: Run metadata tracking and metrics calculation.

Captures:
- Ontology and SHACL versioning
- Triple metrics (ingested, passed, failed, unknown)
- Violation breakdown by constraint code
- Component versions
- Phase 2 readiness flags (inactive)

Metrics enable:
- Repair loop prioritization
- Quality dashboards
- WS5 final report KPI generation
"""

import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

# Constraint code registry (for analytics interpretation)
BLOCKING_CONSTRAINTS = {
    "BC1": "LabelMandatoryShape",
    "BC2": "EvidenceSpanMandatoryShape",
    "BC3": "ConfidenceRangeShape",
    "BC4": "HasDomainShape",
    "BC5": "RequiresSkillShape",
    "BC6": "AssessedByShape",
    "BC7": "AtLevelShape",
    "BC8": "BloomLevelEnumShape",
    "BC9": "PrerequisiteOfNoSelfShape",
    "BC10": "PartOfNoSelfShape",
    "BC11": "TeachesShape",
}

WARNING_CONSTRAINTS = {
    "WC1": "DefinitionRecommendedShape",
    "WC2": "ConfidenceRecommendedShape",
    "WC3": "ForAudienceRecommendedShape",
    "WC4": "MeasuresRecommendedShape",
    "WC5": "AppliesInRecommendedShape",
    "WC6": "ExemplifiesRecommendedShape",
    "WC7": "HighConfidenceCriticalShape",
}


@dataclass
class PipelineRunMetadata:
    """Pipeline run metadata for WS5 Phase 1."""

    # Run identification
    run_id: str = field(default_factory=lambda: str(uuid4()))
    ckb_id: str = ""
    run_type: str = "ingestion"  # ingestion, generation, full
    status: str = "running"  # running, completed, failed
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    completed_at: datetime | None = None

    # Ontology version tracking
    ontology_uri: str = "http://vopa.ai/ontology/v1"
    ontology_version: str = "1.0.0"
    ontology_classes_count: int = 9
    ontology_relations_count: int = 12

    # SHACL validation configuration (independent versioning)
    shacl_version: str = "1.0.0"
    shacl_shapes_hash: str = ""  # SHA-256 of shacl_shapes.ttl
    shacl_constraints_total: int = 18
    shacl_blocking_constraints: int = 11
    shacl_warning_constraints: int = 7

    # Triple metrics
    triples_ingested: int = 0
    triples_shacl_passed: int = 0  # servable
    triples_shacl_failed: int = 0  # human queue
    triples_unknown: int = 0  # excluded from serving

    # Breakdown by relation type
    triples_by_relation: dict[str, int] = field(default_factory=dict)

    # Constraint violation breakdown (debugging/optimization)
    violations_breakdown: dict[str, int] = field(default_factory=dict)  # e.g., {"BC2": 5, "BC4": 2}

    # Component versions
    component_versions: dict[str, str] = field(default_factory=dict)

    # Phase 2 readiness flags (inactive in Phase 1)
    dual_mode_enabled: bool = False
    kill_switch_active: bool = False
    candidate_serving_enabled: bool = False

    # Full metadata JSON (extensibility)
    metadata_json: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for database storage."""
        return {
            "id": self.run_id,
            "ckb_id": self.ckb_id,
            "run_type": self.run_type,
            "status": self.status,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "ontology_uri": self.ontology_uri,
            "ontology_version": self.ontology_version,
            "ontology_classes_count": self.ontology_classes_count,
            "ontology_relations_count": self.ontology_relations_count,
            "shacl_version": self.shacl_version,
            "shacl_shapes_hash": self.shacl_shapes_hash,
            "shacl_constraints_total": self.shacl_constraints_total,
            "shacl_blocking_constraints": self.shacl_blocking_constraints,
            "shacl_warning_constraints": self.shacl_warning_constraints,
            "triples_ingested": self.triples_ingested,
            "triples_shacl_passed": self.triples_shacl_passed,
            "triples_shacl_failed": self.triples_shacl_failed,
            "triples_unknown": self.triples_unknown,
            "triples_by_relation": self.triples_by_relation,
            "violations_breakdown": self.violations_breakdown,
            "component_versions": self.component_versions,
            "dual_mode_enabled": self.dual_mode_enabled,
            "kill_switch_active": self.kill_switch_active,
            "candidate_serving_enabled": self.candidate_serving_enabled,
            "metadata_json": self.metadata_json,
            "created_at": datetime.now(UTC),
        }


@dataclass
class PipelineRunMetrics:
    """Derived KPI metrics for quality dashboards and WS5 final report."""

    # Phase 1 core KPIs
    automation_rate: float = 0.0  # shacl_passed / ingested (target: ≥85%)
    repair_success_rate: float = 0.0  # repaired_passed / shacl_failed (target: ≥70%)
    human_queue_rate: float = 0.0  # final_failures / ingested

    # Quality differentiation
    serving_quality_score: float = 0.0  # (passed_all_18) / total_served (target: ≥85%)

    # Quality trends
    blocking_violation_rate: float = 0.0  # sum(BC) / ingested
    warning_violation_rate: float = 0.0  # sum(WC) / ingested

    # WS5 benchmark KPIs
    parse_failure_rate_first_attempt: float = 0.0
    schema_failure_rate_first_attempt: float = 0.0
    shacl_pass_rate_first_attempt: float = 0.0  # (target: ≥75%)

    # Breakdown for repair prioritization
    top_3_blocking_violations: list[tuple[str, int]] = field(default_factory=list)
    top_3_warning_violations: list[tuple[str, int]] = field(default_factory=list)

    @staticmethod
    def from_metadata(metadata: PipelineRunMetadata) -> "PipelineRunMetrics":
        """Calculate derived metrics from run metadata."""
        metrics = PipelineRunMetrics()

        if metadata.triples_ingested > 0:
            metrics.automation_rate = metadata.triples_shacl_passed / metadata.triples_ingested
            metrics.human_queue_rate = metadata.triples_shacl_failed / metadata.triples_ingested
            metrics.shacl_pass_rate_first_attempt = (
                metadata.triples_shacl_passed / metadata.triples_ingested
            )

        # Calculate violation rates
        if metadata.violations_breakdown and metadata.triples_ingested > 0:
            blocking_violations = sum(
                count
                for code, count in metadata.violations_breakdown.items()
                if code.startswith("BC")
            )
            warning_violations = sum(
                count
                for code, count in metadata.violations_breakdown.items()
                if code.startswith("WC")
            )
            metrics.blocking_violation_rate = blocking_violations / metadata.triples_ingested
            metrics.warning_violation_rate = warning_violations / metadata.triples_ingested

        # Top violations for repair prioritization
        blocking_viols = [
            (k, v) for k, v in metadata.violations_breakdown.items() if k.startswith("BC")
        ]
        warning_viols = [
            (k, v) for k, v in metadata.violations_breakdown.items() if k.startswith("WC")
        ]
        metrics.top_3_blocking_violations = sorted(
            blocking_viols, key=lambda x: x[1], reverse=True
        )[:3]
        metrics.top_3_warning_violations = sorted(warning_viols, key=lambda x: x[1], reverse=True)[
            :3
        ]

        # Serving quality score (triples with no warnings)
        if metadata.triples_shacl_passed > 0:
            # Approximation: triples with no warnings = passed - (warning_violations / constraints)
            # For Phase 1, assume triples passed = no blocking violations
            # Quality score = 1.0 - warning_violation_rate (simplified)
            metrics.serving_quality_score = max(0.0, 1.0 - metrics.warning_violation_rate)

        return metrics


def calculate_shacl_shapes_hash(shacl_shapes_path: Path | str) -> str:
    """Calculate SHA-256 hash of shacl_shapes.ttl for exact reproducibility."""
    path = Path(shacl_shapes_path)
    if not path.exists():
        return ""

    content = path.read_bytes()
    return hashlib.sha256(content).hexdigest()


def get_component_versions() -> dict[str, str]:
    """Get versions of key components for run metadata."""
    # In a real implementation, these would be dynamically imported
    # For now, return static values based on WS5 Phase 1
    return {
        "ontology": "1.0.0",
        "shacl": "1.0.0",
        "mapping_client": "1.0.0",
        "validator": "1.0.0",
        "vopa": "14.0.0",
    }


def create_run_metadata(
    ckb_id: str,
    run_type: str = "ingestion",
    shacl_shapes_path: Path | str | None = None,
) -> PipelineRunMetadata:
    """Create a new pipeline run metadata instance.

    Args:
        ckb_id: Company Knowledge Base ID
        run_type: Type of run (ingestion, generation, full)
        shacl_shapes_path: Path to shacl_shapes.ttl for hash calculation

    Returns:
        PipelineRunMetadata instance ready to be populated
    """
    metadata = PipelineRunMetadata(
        ckb_id=ckb_id,
        run_type=run_type,
        component_versions=get_component_versions(),
    )

    # Calculate SHACL shapes hash if path provided
    if shacl_shapes_path:
        metadata.shacl_shapes_hash = calculate_shacl_shapes_hash(shacl_shapes_path)

    return metadata


def update_triple_metrics(
    metadata: PipelineRunMetadata,
    triples_ingested: int,
    triples_passed: int,
    triples_failed: int,
    triples_unknown: int,
    violations: dict[str, int] | None = None,
    by_relation: dict[str, int] | None = None,
) -> None:
    """Update triple metrics in run metadata.

    Args:
        metadata: Pipeline run metadata to update
        triples_ingested: Total triples ingested
        triples_passed: Triples passing SHACL validation
        triples_failed: Triples failing SHACL validation
        triples_unknown: Unknown territory triples (excluded)
        violations: Violation breakdown by constraint code
        by_relation: Triple counts by relation type
    """
    metadata.triples_ingested = triples_ingested
    metadata.triples_shacl_passed = triples_passed
    metadata.triples_shacl_failed = triples_failed
    metadata.triples_unknown = triples_unknown

    if violations:
        metadata.violations_breakdown = violations
    if by_relation:
        metadata.triples_by_relation = by_relation


def complete_run(metadata: PipelineRunMetadata, status: str = "completed") -> None:
    """Mark run as completed.

    Args:
        metadata: Pipeline run metadata to complete
        status: Final status (completed, failed)
    """
    metadata.completed_at = datetime.now(UTC)
    metadata.status = status
