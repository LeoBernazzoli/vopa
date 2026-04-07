"""Tests for WS5 Phase 1 run metadata tracking."""

import pytest
from pathlib import Path
from datetime import datetime, UTC

from vopa.v14.ontology.run_metadata import (
    PipelineRunMetadata,
    PipelineRunMetrics,
    calculate_shacl_shapes_hash,
    get_component_versions,
    create_run_metadata,
    update_triple_metrics,
    complete_run,
    BLOCKING_CONSTRAINTS,
    WARNING_CONSTRAINTS,
)


class TestPipelineRunMetadata:
    """Test PipelineRunMetadata dataclass."""

    def test_default_initialization(self):
        """Test metadata initializes with correct defaults."""
        metadata = PipelineRunMetadata()

        assert metadata.run_id
        assert metadata.ontology_uri == "http://vopa.ai/ontology/v1"
        assert metadata.ontology_version == "1.0.0"
        assert metadata.ontology_classes_count == 9
        assert metadata.ontology_relations_count == 12
        assert metadata.shacl_version == "1.0.0"
        assert metadata.shacl_constraints_total == 18
        assert metadata.shacl_blocking_constraints == 11
        assert metadata.shacl_warning_constraints == 7
        assert metadata.triples_ingested == 0
        assert metadata.dual_mode_enabled is False
        assert metadata.kill_switch_active is False
        assert metadata.candidate_serving_enabled is False

    def test_to_dict(self):
        """Test conversion to dictionary for database storage."""
        metadata = PipelineRunMetadata(
            ckb_id="ckb_test123",
            run_type="ingestion",
            triples_ingested=100,
        )

        data = metadata.to_dict()

        assert data["id"] == metadata.run_id
        assert data["ckb_id"] == "ckb_test123"
        assert data["run_type"] == "ingestion"
        assert data["triples_ingested"] == 100
        assert "created_at" in data

    def test_phase_2_flags_inactive(self):
        """Test Phase 2 flags are all False in Phase 1."""
        metadata = PipelineRunMetadata()

        assert metadata.dual_mode_enabled is False
        assert metadata.kill_switch_active is False
        assert metadata.candidate_serving_enabled is False


class TestPipelineRunMetrics:
    """Test PipelineRunMetrics calculation."""

    def test_automation_rate_calculation(self):
        """Test automation rate = passed / ingested."""
        metadata = PipelineRunMetadata(
            triples_ingested=100,
            triples_shacl_passed=85,
            triples_shacl_failed=15,
        )

        metrics = PipelineRunMetrics.from_metadata(metadata)

        assert metrics.automation_rate == 0.85
        assert metrics.human_queue_rate == 0.15

    def test_violation_rate_calculation(self):
        """Test violation rates from breakdown."""
        metadata = PipelineRunMetadata(
            triples_ingested=100,
            violations_breakdown={
                "BC2": 10,
                "BC4": 5,
                "WC1": 20,
                "WC2": 15,
            },
        )

        metrics = PipelineRunMetrics.from_metadata(metadata)

        # Blocking: BC2(10) + BC4(5) = 15 / 100 = 0.15
        assert metrics.blocking_violation_rate == 0.15
        # Warning: WC1(20) + WC2(15) = 35 / 100 = 0.35
        assert metrics.warning_violation_rate == 0.35

    def test_top_violations(self):
        """Test top violations extraction for repair prioritization."""
        metadata = PipelineRunMetadata(
            triples_ingested=100,
            violations_breakdown={
                "BC2": 25,
                "BC4": 10,
                "BC5": 5,
                "WC1": 30,
                "WC2": 20,
                "WC3": 10,
            },
        )

        metrics = PipelineRunMetrics.from_metadata(metadata)

        # Top 3 blocking
        assert len(metrics.top_3_blocking_violations) == 3
        assert metrics.top_3_blocking_violations[0] == ("BC2", 25)
        assert metrics.top_3_blocking_violations[1] == ("BC4", 10)
        assert metrics.top_3_blocking_violations[2] == ("BC5", 5)

        # Top 3 warning
        assert len(metrics.top_3_warning_violations) == 3
        assert metrics.top_3_warning_violations[0] == ("WC1", 30)
        assert metrics.top_3_warning_violations[1] == ("WC2", 20)
        assert metrics.top_3_warning_violations[2] == ("WC3", 10)

    def test_serving_quality_score(self):
        """Test serving quality score calculation."""
        metadata = PipelineRunMetadata(
            triples_ingested=100,
            triples_shacl_passed=90,
            violations_breakdown={
                "WC1": 10,
                "WC2": 5,
            },
        )

        metrics = PipelineRunMetrics.from_metadata(metadata)

        # Warning rate = 15/100 = 0.15
        # Quality score = 1.0 - 0.15 = 0.85
        assert metrics.serving_quality_score == 0.85


class TestHelperFunctions:
    """Test helper functions."""

    def test_calculate_shacl_shapes_hash(self):
        """Test SHACL shapes hash calculation."""
        shacl_path = Path(__file__).parent.parent.parent / "src/vopa/v14/ontology/shacl_shapes.ttl"

        if shacl_path.exists():
            hash_value = calculate_shacl_shapes_hash(shacl_path)
            assert len(hash_value) == 64  # SHA-256 is 64 hex chars
            assert hash_value.isalnum()

    def test_calculate_shacl_shapes_hash_nonexistent(self):
        """Test hash calculation with nonexistent file."""
        hash_value = calculate_shacl_shapes_hash("/nonexistent/path.ttl")
        assert hash_value == ""

    def test_get_component_versions(self):
        """Test component versions retrieval."""
        versions = get_component_versions()

        assert "ontology" in versions
        assert "shacl" in versions
        assert versions["ontology"] == "1.0.0"
        assert versions["shacl"] == "1.0.0"

    def test_create_run_metadata(self):
        """Test run metadata factory function."""
        metadata = create_run_metadata(
            ckb_id="ckb_test123",
            run_type="ingestion",
        )

        assert metadata.ckb_id == "ckb_test123"
        assert metadata.run_type == "ingestion"
        assert metadata.component_versions
        assert metadata.status == "running"

    def test_create_run_metadata_with_shacl_hash(self):
        """Test run metadata creation with SHACL hash calculation."""
        shacl_path = Path(__file__).parent.parent.parent / "src/vopa/v14/ontology/shacl_shapes.ttl"

        if shacl_path.exists():
            metadata = create_run_metadata(
                ckb_id="ckb_test123",
                shacl_shapes_path=shacl_path,
            )

            assert len(metadata.shacl_shapes_hash) == 64

    def test_update_triple_metrics(self):
        """Test triple metrics update."""
        metadata = PipelineRunMetadata()

        update_triple_metrics(
            metadata,
            triples_ingested=100,
            triples_passed=85,
            triples_failed=10,
            triples_unknown=5,
            violations={"BC2": 5, "WC1": 10},
            by_relation={"hasDomain": 30, "requiresSkill": 25},
        )

        assert metadata.triples_ingested == 100
        assert metadata.triples_shacl_passed == 85
        assert metadata.triples_shacl_failed == 10
        assert metadata.triples_unknown == 5
        assert metadata.violations_breakdown == {"BC2": 5, "WC1": 10}
        assert metadata.triples_by_relation == {"hasDomain": 30, "requiresSkill": 25}

    def test_complete_run(self):
        """Test run completion."""
        metadata = PipelineRunMetadata()
        assert metadata.completed_at is None
        assert metadata.status == "running"

        complete_run(metadata, status="completed")

        assert metadata.completed_at is not None
        assert metadata.status == "completed"

    def test_complete_run_failed(self):
        """Test run completion with failed status."""
        metadata = PipelineRunMetadata()

        complete_run(metadata, status="failed")

        assert metadata.status == "failed"


class TestConstraintRegistries:
    """Test constraint code registries."""

    def test_blocking_constraints_complete(self):
        """Test blocking constraints registry has all 11 codes."""
        assert len(BLOCKING_CONSTRAINTS) == 11
        assert "BC1" in BLOCKING_CONSTRAINTS
        assert "BC11" in BLOCKING_CONSTRAINTS
        assert BLOCKING_CONSTRAINTS["BC1"] == "LabelMandatoryShape"
        assert BLOCKING_CONSTRAINTS["BC11"] == "TeachesShape"

    def test_warning_constraints_complete(self):
        """Test warning constraints registry has all 7 codes."""
        assert len(WARNING_CONSTRAINTS) == 7
        assert "WC1" in WARNING_CONSTRAINTS
        assert "WC7" in WARNING_CONSTRAINTS
        assert WARNING_CONSTRAINTS["WC1"] == "DefinitionRecommendedShape"
        assert WARNING_CONSTRAINTS["WC7"] == "HighConfidenceCriticalShape"


class TestEndToEndScenario:
    """Test complete run metadata lifecycle."""

    def test_complete_run_lifecycle(self):
        """Test creating, updating, and completing a run."""
        # 1. Create run
        metadata = create_run_metadata(
            ckb_id="ckb_e2e_test",
            run_type="ingestion",
        )
        assert metadata.status == "running"
        assert metadata.started_at

        # 2. Update metrics during ingestion
        update_triple_metrics(
            metadata,
            triples_ingested=150,
            triples_passed=130,
            triples_failed=15,
            triples_unknown=5,
            violations={
                "BC2": 8,
                "BC4": 7,
                "WC1": 20,
                "WC2": 15,
            },
            by_relation={
                "hasDomain": 40,
                "requiresSkill": 30,
                "assessedBy": 25,
                "atLevel": 35,
            },
        )

        # 3. Complete run
        complete_run(metadata, status="completed")
        assert metadata.status == "completed"
        assert metadata.completed_at

        # 4. Calculate metrics
        metrics = PipelineRunMetrics.from_metadata(metadata)
        assert metrics.automation_rate == pytest.approx(130 / 150, rel=0.01)
        assert metrics.human_queue_rate == pytest.approx(15 / 150, rel=0.01)
        assert metrics.top_3_blocking_violations[0][0] == "BC2"

        # 5. Verify database-ready format
        db_data = metadata.to_dict()
        assert db_data["ckb_id"] == "ckb_e2e_test"
        assert db_data["status"] == "completed"
        assert db_data["triples_ingested"] == 150
