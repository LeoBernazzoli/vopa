"""WS5 Wave 1 / A1 - Factory Ontology Parameter Wiring Tests.

Tests that factory correctly accepts and propagates all ontology parameters
to the ingestion pipeline.
"""

import pytest
from unittest.mock import MagicMock

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.factory import (
    create_ingestion_pipeline,
    create_ingestion_service,
)


class TestFactoryOntologyParams:
    """Test ontology parameter wiring through factory."""

    def test_create_ingestion_pipeline_accepts_ontology_params(self):
        """Factory should accept all 5 ontology parameters."""
        ckb = CompanyKnowledgeBase()

        # Create mock ontology components
        mapping_client = MagicMock()
        shacl = MagicMock()
        cycle = MagicMock()
        repair = MagicMock()

        # Should not raise
        pipeline = create_ingestion_pipeline(
            ckb=ckb,
            enable_ontology_processing=True,
            ontology_mapping_client=mapping_client,
            shacl_validator=shacl,
            cycle_validator=cycle,
            repair_loop=repair,
        )

        # Verify pipeline has attributes set
        assert pipeline.enable_ontology_processing is True
        assert pipeline.ontology_mapping_client is mapping_client
        assert pipeline.shacl_validator is shacl
        assert pipeline.cycle_validator is cycle
        assert pipeline.repair_loop is repair

    def test_create_ingestion_pipeline_defaults_maintain_backward_compat(self):
        """Default values should maintain current behavior (ontology disabled)."""
        ckb = CompanyKnowledgeBase()

        pipeline = create_ingestion_pipeline(ckb=ckb)

        # Defaults should disable ontology processing
        assert pipeline.enable_ontology_processing is False
        assert pipeline.ontology_mapping_client is None
        assert pipeline.shacl_validator is None
        assert pipeline.cycle_validator is None
        assert pipeline.repair_loop is None

    def test_create_ingestion_pipeline_partial_ontology_config(self):
        """Should allow partial ontology configuration."""
        ckb = CompanyKnowledgeBase()
        mapping_client = MagicMock()

        # Enable but only provide mapping client
        pipeline = create_ingestion_pipeline(
            ckb=ckb,
            enable_ontology_processing=True,
            ontology_mapping_client=mapping_client,
        )

        assert pipeline.enable_ontology_processing is True
        assert pipeline.ontology_mapping_client is mapping_client
        assert pipeline.shacl_validator is None
        assert pipeline.cycle_validator is None
        assert pipeline.repair_loop is None

    def test_create_ingestion_service_accepts_ontology_params(self):
        """Service factory should accept and propagate ontology params."""
        ckb = CompanyKnowledgeBase()

        mapping_client = MagicMock()
        shacl = MagicMock()
        cycle = MagicMock()
        repair = MagicMock()

        service = create_ingestion_service(
            ckb=ckb,
            db_path=":memory:",
            enable_ontology_processing=True,
            ontology_mapping_client=mapping_client,
            shacl_validator=shacl,
            cycle_validator=cycle,
            repair_loop=repair,
        )

        # Check pipeline has ontology params
        pipeline = service.pipeline
        assert pipeline.enable_ontology_processing is True
        assert pipeline.ontology_mapping_client is mapping_client
        assert pipeline.shacl_validator is shacl
        assert pipeline.cycle_validator is cycle
        assert pipeline.repair_loop is repair

    def test_create_ingestion_service_defaults_backward_compat(self):
        """Service factory defaults should maintain backward compatibility."""
        ckb = CompanyKnowledgeBase()

        service = create_ingestion_service(
            ckb=ckb,
            db_path=":memory:",
        )

        pipeline = service.pipeline
        assert pipeline.enable_ontology_processing is False
        assert pipeline.ontology_mapping_client is None
        assert pipeline.shacl_validator is None
        assert pipeline.cycle_validator is None
        assert pipeline.repair_loop is None

    def test_ontology_params_with_other_factory_params(self):
        """Ontology params should coexist with other factory parameters."""
        ckb = CompanyKnowledgeBase()
        anthropic_client = MagicMock()
        openai_client = MagicMock()
        mapping_client = MagicMock()

        pipeline = create_ingestion_pipeline(
            ckb=ckb,
            anthropic_client=anthropic_client,
            openai_client=openai_client,
            k_voting=3,
            normalize_entities=True,
            enable_ontology_processing=True,
            ontology_mapping_client=mapping_client,
        )

        # Check all params set correctly
        assert pipeline.normalize_entities is True
        assert pipeline.enable_ontology_processing is True
        assert pipeline.ontology_mapping_client is mapping_client
        assert pipeline.llm is not None  # Should be set due to normalize_entities

    def test_ontology_disabled_by_default_even_with_clients(self):
        """Even with ontology clients provided, should remain disabled unless flag set."""
        ckb = CompanyKnowledgeBase()
        mapping_client = MagicMock()

        pipeline = create_ingestion_pipeline(
            ckb=ckb,
            ontology_mapping_client=mapping_client,
            # Note: enable_ontology_processing NOT set (defaults to False)
        )

        # Should have client but processing disabled
        assert pipeline.enable_ontology_processing is False
        assert pipeline.ontology_mapping_client is mapping_client

    def test_all_five_ontology_params_independent(self):
        """All 5 ontology parameters should be independently settable."""
        ckb = CompanyKnowledgeBase()

        mock1 = MagicMock(name="mapping")
        mock2 = MagicMock(name="shacl")
        mock3 = MagicMock(name="cycle")
        mock4 = MagicMock(name="repair")

        pipeline = create_ingestion_pipeline(
            ckb=ckb,
            enable_ontology_processing=True,
            ontology_mapping_client=mock1,
            shacl_validator=mock2,
            cycle_validator=mock3,
            repair_loop=mock4,
        )

        # Each should be independently accessible
        assert pipeline.enable_ontology_processing is True
        assert pipeline.ontology_mapping_client is mock1
        assert pipeline.shacl_validator is mock2
        assert pipeline.cycle_validator is mock3
        assert pipeline.repair_loop is mock4

        # They should be different objects
        assert mock1 is not mock2
        assert mock2 is not mock3
        assert mock3 is not mock4
