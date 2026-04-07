"""Tests for WS5 Phase 1 run metadata database persistence.

NOTE: These tests validate the repository logic and data transformations.
Full integration tests with PostgreSQL will be done in the real benchmark execution.
"""

import pytest
from datetime import datetime, UTC

from vopa.v14.db.tables import V14PipelineRunModel
from vopa.v14.ontology.run_metadata import (
    PipelineRunMetadata,
    create_run_metadata,
    update_triple_metrics,
    complete_run,
)


class TestRunMetadataToDict:
    """Test PipelineRunMetadata.to_dict() for database persistence."""

    def test_to_dict_basic_fields(self):
        """Test basic fields are included in to_dict output."""
        metadata = create_run_metadata(
            ckb_id="ckb_test123",
            run_type="ingestion",
        )

        data = metadata.to_dict()

        assert data["id"] == metadata.run_id
        assert data["ckb_id"] == "ckb_test123"
        assert data["run_type"] == "ingestion"
        assert data["status"] == "running"
        assert isinstance(data["started_at"], datetime)

    def test_to_dict_ontology_fields(self):
        """Test ontology version fields."""
        metadata = create_run_metadata(ckb_id="ckb_onto")

        data = metadata.to_dict()

        assert data["ontology_uri"] == "http://vopa.ai/ontology/v1"
        assert data["ontology_version"] == "1.0.0"
        assert data["ontology_classes_count"] == 9
        assert data["ontology_relations_count"] == 12

    def test_to_dict_shacl_fields(self):
        """Test SHACL validation configuration fields."""
        metadata = create_run_metadata(ckb_id="ckb_shacl")

        data = metadata.to_dict()

        assert data["shacl_version"] == "1.0.0"
        assert data["shacl_constraints_total"] == 18
        assert data["shacl_blocking_constraints"] == 11
        assert data["shacl_warning_constraints"] == 7

    def test_to_dict_triple_metrics(self):
        """Test triple metrics fields."""
        metadata = create_run_metadata(ckb_id="ckb_metrics")

        update_triple_metrics(
            metadata,
            triples_ingested=150,
            triples_passed=130,
            triples_failed=15,
            triples_unknown=5,
            violations={"BC2": 8, "WC1": 12},
            by_relation={"hasDomain": 40},
        )

        data = metadata.to_dict()

        assert data["triples_ingested"] == 150
        assert data["triples_shacl_passed"] == 130
        assert data["triples_shacl_failed"] == 15
        assert data["triples_unknown"] == 5
        assert data["violations_breakdown"] == {"BC2": 8, "WC1": 12}
        assert data["triples_by_relation"] == {"hasDomain": 40}

    def test_to_dict_phase_2_flags(self):
        """Test Phase 2 readiness flags."""
        metadata = create_run_metadata(ckb_id="ckb_flags")

        data = metadata.to_dict()

        assert data["dual_mode_enabled"] is False
        assert data["kill_switch_active"] is False
        assert data["candidate_serving_enabled"] is False

    def test_to_dict_component_versions(self):
        """Test component versions field."""
        metadata = create_run_metadata(ckb_id="ckb_versions")

        data = metadata.to_dict()

        assert isinstance(data["component_versions"], dict)
        assert "ontology" in data["component_versions"]
        assert data["component_versions"]["ontology"] == "1.0.0"

    def test_to_dict_completed_run(self):
        """Test completed run fields."""
        metadata = create_run_metadata(ckb_id="ckb_complete")
        complete_run(metadata, status="completed")

        data = metadata.to_dict()

        assert data["status"] == "completed"
        assert data["completed_at"] is not None
        assert isinstance(data["completed_at"], datetime)


class TestOrmModelCompatibility:
    """Test that to_dict() output is compatible with V14PipelineRunModel."""

    def test_orm_model_creation(self):
        """Test creating ORM model from metadata dict."""
        metadata = create_run_metadata(
            ckb_id="ckb_orm_test",
            run_type="ingestion",
        )

        update_triple_metrics(
            metadata,
            triples_ingested=100,
            triples_passed=90,
            triples_failed=10,
            triples_unknown=0,
        )

        data = metadata.to_dict()

        # Create ORM model (this validates field compatibility)
        model = V14PipelineRunModel(
            id=data["id"],
            ckb_id=data["ckb_id"],
            run_type=data["run_type"],
            status=data["status"],
            started_at=data["started_at"],
            completed_at=data["completed_at"],
            ontology_uri=data["ontology_uri"],
            ontology_version=data["ontology_version"],
            ontology_classes_count=data["ontology_classes_count"],
            ontology_relations_count=data["ontology_relations_count"],
            shacl_version=data["shacl_version"],
            shacl_shapes_hash=data["shacl_shapes_hash"],
            shacl_constraints_total=data["shacl_constraints_total"],
            shacl_blocking_constraints=data["shacl_blocking_constraints"],
            shacl_warning_constraints=data["shacl_warning_constraints"],
            triples_ingested=data["triples_ingested"],
            triples_shacl_passed=data["triples_shacl_passed"],
            triples_shacl_failed=data["triples_shacl_failed"],
            triples_unknown=data["triples_unknown"],
            triples_by_relation=data["triples_by_relation"],
            violations_breakdown=data["violations_breakdown"],
            component_versions=data["component_versions"],
            dual_mode_enabled=data["dual_mode_enabled"],
            kill_switch_active=data["kill_switch_active"],
            candidate_serving_enabled=data["candidate_serving_enabled"],
            metadata_json=data["metadata_json"],
        )

        # Verify model fields
        assert model.id == metadata.run_id
        assert model.ckb_id == "ckb_orm_test"
        assert model.triples_ingested == 100
        assert model.triples_shacl_passed == 90


class TestRunLifecycle:
    """Test complete run lifecycle data transformations."""

    def test_full_lifecycle_to_dict(self):
        """Test creating, updating, and completing a run produces valid data."""
        # 1. Create run
        metadata = create_run_metadata(
            ckb_id="ckb_lifecycle",
            run_type="ingestion",
        )

        data1 = metadata.to_dict()
        assert data1["status"] == "running"
        assert data1["completed_at"] is None

        # 2. Update metrics
        update_triple_metrics(
            metadata,
            triples_ingested=200,
            triples_passed=180,
            triples_failed=15,
            triples_unknown=5,
            violations={"BC2": 10, "BC4": 5},
            by_relation={"hasDomain": 50},
        )

        data2 = metadata.to_dict()
        assert data2["triples_ingested"] == 200
        assert data2["triples_shacl_passed"] == 180
        assert data2["status"] == "running"  # Still running

        # 3. Complete run
        complete_run(metadata, status="completed")

        data3 = metadata.to_dict()
        assert data3["status"] == "completed"
        assert data3["completed_at"] is not None
        assert data3["triples_ingested"] == 200  # Metrics preserved

    def test_failed_run_lifecycle(self):
        """Test failed run produces valid data."""
        metadata = create_run_metadata(
            ckb_id="ckb_failed",
            run_type="ingestion",
        )

        # Simulate failure
        metadata.metadata_json["error"] = "Validation failed"
        complete_run(metadata, status="failed")

        data = metadata.to_dict()
        assert data["status"] == "failed"
        assert data["completed_at"] is not None
        assert "error" in data["metadata_json"]


class TestIngestionServiceIntegration:
    """Test IngestionService integration points."""

    def test_ingestion_service_metadata_structure(self):
        """Test that IngestionService can create proper run metadata."""
        # Simulate what IngestionService.async_ingest_and_save() does
        ckb_id = "ckb_service_test"
        run_metadata = create_run_metadata(
            ckb_id=ckb_id,
            run_type="ingestion",
        )

        # Simulate metrics update
        update_triple_metrics(
            run_metadata,
            triples_ingested=150,
            triples_passed=130,
            triples_failed=15,
            triples_unknown=5,
        )

        # Complete run
        complete_run(run_metadata, status="completed")

        # Verify data is ready for persistence
        data = run_metadata.to_dict()
        assert data["ckb_id"] == ckb_id
        assert data["run_type"] == "ingestion"
        assert data["status"] == "completed"
        assert data["triples_ingested"] == 150

    def test_run_metadata_with_shacl_hash(self):
        """Test run metadata can include SHACL shapes hash."""
        from pathlib import Path
        from vopa.v14.ontology.run_metadata import calculate_shacl_shapes_hash

        # Check if shacl_shapes.ttl exists
        shacl_path = Path(__file__).parent.parent.parent / "src/vopa/v14/ontology/shacl_shapes.ttl"

        if shacl_path.exists():
            metadata = create_run_metadata(
                ckb_id="ckb_shacl_hash",
                shacl_shapes_path=shacl_path,
            )

            assert len(metadata.shacl_shapes_hash) == 64  # SHA-256
            data = metadata.to_dict()
            assert data["shacl_shapes_hash"] == metadata.shacl_shapes_hash


class TestAcceptanceCriteria:
    """Test acceptance criteria from Wave A, section A4."""

    def test_each_run_produces_db_ready_data(self):
        """Test each run produces data ready for v14_pipeline_runs table."""
        metadata = create_run_metadata(
            ckb_id="ckb_acceptance",
            run_type="ingestion",
        )

        data = metadata.to_dict()

        # All required table columns present
        required_fields = [
            "id", "ckb_id", "run_type", "status", "started_at",
            "ontology_uri", "ontology_version",
            "shacl_version", "shacl_shapes_hash",
            "triples_ingested", "triples_shacl_passed",
            "component_versions",
        ]

        for field in required_fields:
            assert field in data, f"Missing required field: {field}"

    def test_component_versions_captured(self):
        """Test component versions are captured."""
        from vopa.v14.ontology.run_metadata import get_component_versions

        versions = get_component_versions()

        assert "ontology" in versions
        assert "shacl" in versions
        assert versions["ontology"] == "1.0.0"
        assert versions["shacl"] == "1.0.0"

    def test_metrics_captured(self):
        """Test run metrics are captured."""
        metadata = create_run_metadata(ckb_id="ckb_metrics_test")

        update_triple_metrics(
            metadata,
            triples_ingested=100,
            triples_passed=85,
            triples_failed=10,
            triples_unknown=5,
        )

        data = metadata.to_dict()

        # Success/failure counts
        assert data["triples_ingested"] == 100
        assert data["triples_shacl_passed"] == 85
        assert data["triples_shacl_failed"] == 10
        assert data["triples_unknown"] == 5

        # Calculate automation rate
        automation_rate = data["triples_shacl_passed"] / data["triples_ingested"]
        assert automation_rate == 0.85
