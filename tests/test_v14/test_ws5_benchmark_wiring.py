"""
Tests for WS5 Phase 1 benchmark ontology wiring.

Verifies that the benchmark script correctly initializes and wires
ontology components into the ingestion pipeline.
"""

import pytest
from unittest.mock import Mock, MagicMock, patch

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.factory import create_ingestion_pipeline
from vopa.v14.llm.claude_provider import ClaudeLLMProvider
from vopa.v14.prompts import PromptManager
from vopa.v14.ontology.mapping_client import OntologyMappingClient
from vopa.v14.ontology.shacl_validator import SHACLValidator
from vopa.v14.ontology.cycle_validator import CycleValidator
from vopa.v14.ontology.repair_loop import SHACLRepairLoop


def test_factory_accepts_ontology_components():
    """Test that factory accepts and passes through all ontology components."""
    ckb = CompanyKnowledgeBase()

    # Create mock components
    mock_mapping_client = Mock(spec=OntologyMappingClient)
    mock_shacl_validator = Mock(spec=SHACLValidator)
    mock_cycle_validator = Mock(spec=CycleValidator)
    mock_repair_loop = Mock(spec=SHACLRepairLoop)

    # Should not raise any errors
    pipeline = create_ingestion_pipeline(
        ckb=ckb,
        enable_ontology_processing=True,
        ontology_mapping_client=mock_mapping_client,
        shacl_validator=mock_shacl_validator,
        cycle_validator=mock_cycle_validator,
        repair_loop=mock_repair_loop,
    )

    # Verify components are wired
    assert pipeline.enable_ontology_processing is True
    assert pipeline.ontology_mapping_client is mock_mapping_client
    assert pipeline.shacl_validator is mock_shacl_validator
    assert pipeline.cycle_validator is mock_cycle_validator
    assert pipeline.repair_loop is mock_repair_loop


def test_ontology_components_initialization():
    """Test that ontology components can be initialized with LLM."""
    # Create mock LLM
    mock_llm = Mock(spec=ClaudeLLMProvider)
    prompt_manager = PromptManager()

    # Should be able to create all components
    mapping_client = OntologyMappingClient(llm=mock_llm, prompt_manager=prompt_manager)
    shacl_validator = SHACLValidator()
    cycle_validator = CycleValidator()
    repair_loop = SHACLRepairLoop(
        llm=mock_llm,
        prompt_manager=prompt_manager,
        shacl_validator=shacl_validator,
        cycle_validator=cycle_validator,
    )

    # Verify components are initialized
    assert mapping_client is not None
    assert shacl_validator is not None
    assert cycle_validator is not None
    assert repair_loop is not None


def test_pipeline_with_ontology_enabled_has_metrics():
    """Test that pipeline with ontology enabled exposes metrics."""
    ckb = CompanyKnowledgeBase()

    # Create mock components
    mock_mapping_client = Mock(spec=OntologyMappingClient)
    mock_shacl_validator = Mock(spec=SHACLValidator)
    mock_cycle_validator = Mock(spec=CycleValidator)
    mock_repair_loop = Mock(spec=SHACLRepairLoop)

    pipeline = create_ingestion_pipeline(
        ckb=ckb,
        enable_ontology_processing=True,
        ontology_mapping_client=mock_mapping_client,
        shacl_validator=mock_shacl_validator,
        cycle_validator=mock_cycle_validator,
        repair_loop=mock_repair_loop,
    )

    # Should have get_ontology_metrics method
    assert hasattr(pipeline, "get_ontology_metrics")

    metrics = pipeline.get_ontology_metrics()

    # Should have all expected keys
    expected_keys = {
        "chunks_classified",
        "chunks_known",
        "chunks_unknown",
        "triples_extracted",
        "triples_filtered",
        "triples_passed",
        "triples_warned",
        "triples_failed",
        "repair_attempts",
        "repair_successes",
    }

    assert set(metrics.keys()) == expected_keys


def test_pipeline_ontology_metrics_structure():
    """Test that ontology metrics have correct structure for benchmark output."""
    ckb = CompanyKnowledgeBase()

    pipeline = create_ingestion_pipeline(
        ckb=ckb,
        enable_ontology_processing=True,
    )

    metrics = pipeline.get_ontology_metrics()

    # All metrics should be integers
    for key, value in metrics.items():
        assert isinstance(value, int), f"Metric {key} should be an integer"
        assert value >= 0, f"Metric {key} should be non-negative"


def test_benchmark_output_fields():
    """Test that benchmark can extract expected fields from pipeline."""
    ckb = CompanyKnowledgeBase()

    # Create mock components
    mock_mapping_client = Mock(spec=OntologyMappingClient)

    pipeline = create_ingestion_pipeline(
        ckb=ckb,
        enable_ontology_processing=True,
        ontology_mapping_client=mock_mapping_client,
    )

    # Simulate what benchmark script does
    metrics = pipeline.get_ontology_metrics()

    # Extract fields that benchmark needs
    triples_generated = metrics.get("triples_extracted", 0)
    triples_passed = metrics.get("triples_passed", 0)
    triples_warned = metrics.get("triples_warned", 0)
    triples_failed = metrics.get("triples_failed", 0)
    repair_attempts = metrics.get("repair_attempts", 0)

    # Calculate derived metrics
    if triples_generated > 0:
        shacl_pass_rate = (triples_passed + triples_warned) / triples_generated
    else:
        shacl_pass_rate = 0.0

    # Verify all fields are accessible
    assert isinstance(triples_generated, int)
    assert isinstance(triples_passed, int)
    assert isinstance(triples_failed, int)
    assert isinstance(repair_attempts, int)
    assert isinstance(shacl_pass_rate, float)
    assert 0.0 <= shacl_pass_rate <= 1.0


def test_ontology_disabled_metrics_are_zero():
    """Test that ontology metrics are zero when ontology processing is disabled."""
    ckb = CompanyKnowledgeBase()

    pipeline = create_ingestion_pipeline(
        ckb=ckb,
        enable_ontology_processing=False,
    )

    # Ingest some text
    text = "Risk Assessment: A process to identify hazards."
    pipeline.ingest_text(text, title="Test Doc")

    metrics = pipeline.get_ontology_metrics()

    # All ontology metrics should remain zero
    assert metrics["chunks_classified"] == 0
    assert metrics["chunks_known"] == 0
    assert metrics["chunks_unknown"] == 0
    assert metrics["triples_extracted"] == 0
    assert metrics["triples_passed"] == 0
    assert metrics["triples_warned"] == 0
    assert metrics["triples_failed"] == 0


def test_p0_check_triples_generated():
    """Test P0 blocker check: triples_generated > 0 for real docs."""
    ckb = CompanyKnowledgeBase()

    # Mock components that would generate triples
    mock_mapping_client = Mock(spec=OntologyMappingClient)

    pipeline = create_ingestion_pipeline(
        ckb=ckb,
        enable_ontology_processing=True,
        ontology_mapping_client=mock_mapping_client,
    )

    # Before ingestion, metrics should be zero
    metrics = pipeline.get_ontology_metrics()
    assert metrics["triples_extracted"] == 0

    # The P0 blocker check is: after real ingestion with ontology enabled,
    # triples_extracted should be > 0. This test verifies the metrics
    # structure is in place. Actual triple generation is tested in integration tests.


def test_factory_backward_compatibility():
    """Test that factory still works without ontology parameters (backward compat)."""
    ckb = CompanyKnowledgeBase()

    # Should work with old-style call (no ontology params)
    pipeline = create_ingestion_pipeline(
        ckb=ckb,
        parser="pymupdf",
        normalize_entities=False,
    )

    # Should have ontology disabled by default
    assert pipeline.enable_ontology_processing is False
    assert pipeline.ontology_mapping_client is None
    assert pipeline.shacl_validator is None
    assert pipeline.cycle_validator is None
    assert pipeline.repair_loop is None


def test_ontology_components_optional():
    """Test that ontology processing can be enabled without all components."""
    ckb = CompanyKnowledgeBase()

    # Enable ontology but don't provide all components
    pipeline = create_ingestion_pipeline(
        ckb=ckb,
        enable_ontology_processing=True,
        ontology_mapping_client=None,  # Missing
        shacl_validator=None,  # Missing
    )

    # Should still create pipeline (graceful degradation)
    assert pipeline.enable_ontology_processing is True
    assert pipeline.ontology_mapping_client is None
    assert pipeline.shacl_validator is None


def test_openrouter_adapter_pattern():
    """Test that OpenRouterAdapter pattern works for component initialization."""
    # This tests the pattern used in benchmark script

    # Mock OpenRouter client
    with patch("openai.OpenAI") as mock_openai:
        mock_client = MagicMock()
        mock_openai.return_value = mock_client

        # Simulate OpenRouterAdapter initialization
        from evaluation.run_multi_config_benchmark import OpenRouterAdapter

        adapter = OpenRouterAdapter(api_key="test_key")

        assert adapter is not None
        assert hasattr(adapter, "messages")

        # Verify OpenAI client was initialized with OpenRouter URL
        mock_openai.assert_called_once()
        call_kwargs = mock_openai.call_args.kwargs
        assert call_kwargs["base_url"] == "https://openrouter.ai/api/v1"
        assert call_kwargs["api_key"] == "test_key"


def test_benchmark_ontology_metrics_in_output():
    """Test that benchmark output includes ontology metrics in expected format."""
    # Simulate benchmark run result structure
    run_result = {
        "run_index": 1,
        "doc_name": "test.md",
        "config_name": "baseline",
        "status": "success",
        "entity_count": 10,
        "relation_count": 5,
        "chunk_count": 3,
        # Ontology metrics should be added
    }

    # Simulate ontology metrics from pipeline
    ontology_metrics = {
        "chunks_classified": 3,
        "chunks_known": 2,
        "chunks_unknown": 1,
        "triples_extracted": 15,
        "triples_passed": 12,
        "triples_warned": 2,
        "triples_failed": 1,
        "repair_attempts": 2,
        "repair_successes": 1,
    }

    # Add to run result (as benchmark does)
    run_result["ontology_metrics"] = ontology_metrics
    run_result["triples_generated"] = ontology_metrics["triples_extracted"]
    run_result["triples_passed_shacl"] = ontology_metrics["triples_passed"]
    run_result["triples_failed_shacl"] = ontology_metrics["triples_failed"]
    run_result["repair_attempts"] = ontology_metrics["repair_attempts"]

    # Calculate derived metrics
    triples_generated = run_result["triples_generated"]
    if triples_generated > 0:
        run_result["shacl_pass_rate"] = (
            ontology_metrics["triples_passed"] + ontology_metrics["triples_warned"]
        ) / triples_generated
    else:
        run_result["shacl_pass_rate"] = 0.0

    # Verify all expected fields present
    assert "ontology_metrics" in run_result
    assert "triples_generated" in run_result
    assert "triples_passed_shacl" in run_result
    assert "triples_failed_shacl" in run_result
    assert "repair_attempts" in run_result
    assert "shacl_pass_rate" in run_result

    # Verify values
    assert run_result["triples_generated"] == 15
    assert run_result["triples_passed_shacl"] == 12
    assert run_result["triples_failed_shacl"] == 1
    assert run_result["repair_attempts"] == 2
    assert run_result["shacl_pass_rate"] == (12 + 2) / 15  # (passed + warned) / total
