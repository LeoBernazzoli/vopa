"""Unit tests for WS5 JSON schema lock and mapping client.

Tests:
1. Schema validation (pass/fail cases)
2. Parse retry (max 2 attempts)
3. Schema retry (max 2 attempts)
4. Reject protocol
5. Enum enforcement (class/predicate)
6. Evidence span validation
7. Integration with LLM provider
"""

import json
from unittest.mock import Mock

from vopa.v14.ontology.constants import OntologyClass, OntologyPredicate
from vopa.v14.ontology.mapping_client import (
    MAX_PARSE_RETRIES,
    MAX_SCHEMA_RETRIES,
    MappingResult,
    OntologyMappingClient,
)
from vopa.v14.ontology.schema import (
    EvidenceSpan,
    OntologyTriple,
    SchemaValidationResult,
    parse_triples,
    validate_schema,
)

# --- Schema Validation Tests ---


def test_schema_validator_pass_single_triple():
    """Test schema validation with a valid single triple."""
    data = {
        "triples": [
            {
                "subject": "haccp_system",
                "subject_class": "Procedure",
                "predicate": "governedBy",
                "object": "food_safety_policy",
                "object_class": "Policy",
                "confidence": 0.9,
                "evidence_span": {
                    "chunk_id": "chunk_1",
                    "start_offset": 10,
                    "end_offset": 50,
                    "text_snippet": "HACCP system governed by food safety policy",
                },
            }
        ]
    }

    result, errors = validate_schema(data)
    assert result == SchemaValidationResult.PASS
    assert errors == []


def test_schema_validator_pass_empty_triples():
    """Test schema validation with empty triples array."""
    data = {"triples": []}

    result, errors = validate_schema(data)
    assert result == SchemaValidationResult.PASS
    assert errors == []


def test_schema_validator_fail_missing_triples_key():
    """Test schema validation fails when triples key is missing."""
    data = {"wrong_key": []}

    result, errors = validate_schema(data)
    assert result == SchemaValidationResult.FAIL
    assert len(errors) > 0
    assert "triples" in errors[0].lower()


def test_schema_validator_fail_invalid_class_enum():
    """Test schema validation fails with invalid class enum."""
    data = {
        "triples": [
            {
                "subject": "haccp",
                "subject_class": "InvalidClass",  # Not in enum
                "predicate": "governedBy",
                "object": "policy",
                "object_class": "Policy",
                "confidence": 0.9,
                "evidence_span": {
                    "chunk_id": "chunk_1",
                    "start_offset": 10,
                    "end_offset": 50,
                    "text_snippet": "text",
                },
            }
        ]
    }

    result, errors = validate_schema(data)
    assert result == SchemaValidationResult.FAIL
    assert len(errors) > 0
    assert "subject_class" in errors[0].lower() or "invalidclass" in errors[0].lower()


def test_schema_validator_fail_invalid_predicate_enum():
    """Test schema validation fails with invalid predicate enum."""
    data = {
        "triples": [
            {
                "subject": "haccp",
                "subject_class": "Procedure",
                "predicate": "invalidPredicate",  # Not in enum
                "object": "policy",
                "object_class": "Policy",
                "confidence": 0.9,
                "evidence_span": {
                    "chunk_id": "chunk_1",
                    "start_offset": 10,
                    "end_offset": 50,
                    "text_snippet": "text",
                },
            }
        ]
    }

    result, errors = validate_schema(data)
    assert result == SchemaValidationResult.FAIL
    assert len(errors) > 0


def test_schema_validator_fail_missing_evidence_span():
    """Test schema validation fails when evidence_span is missing."""
    data = {
        "triples": [
            {
                "subject": "haccp",
                "subject_class": "Procedure",
                "predicate": "governedBy",
                "object": "policy",
                "object_class": "Policy",
                "confidence": 0.9,
                # Missing evidence_span
            }
        ]
    }

    result, errors = validate_schema(data)
    assert result == SchemaValidationResult.FAIL
    assert len(errors) > 0
    assert "evidence_span" in errors[0].lower()


def test_schema_validator_fail_invalid_confidence_range():
    """Test schema validation fails with confidence out of range."""
    data = {
        "triples": [
            {
                "subject": "haccp",
                "subject_class": "Procedure",
                "predicate": "governedBy",
                "object": "policy",
                "object_class": "Policy",
                "confidence": 1.5,  # Out of range [0.0, 1.0]
                "evidence_span": {
                    "chunk_id": "chunk_1",
                    "start_offset": 10,
                    "end_offset": 50,
                    "text_snippet": "text",
                },
            }
        ]
    }

    result, errors = validate_schema(data)
    assert result == SchemaValidationResult.FAIL
    assert len(errors) > 0


def test_schema_validator_fail_invalid_offset_range():
    """Test schema validation fails when end_offset <= start_offset."""
    data = {
        "triples": [
            {
                "subject": "haccp",
                "subject_class": "Procedure",
                "predicate": "governedBy",
                "object": "policy",
                "object_class": "Policy",
                "confidence": 0.9,
                "evidence_span": {
                    "chunk_id": "chunk_1",
                    "start_offset": 50,
                    "end_offset": 50,  # end <= start
                    "text_snippet": "text",
                },
            }
        ]
    }

    result, errors = validate_schema(data)
    assert result == SchemaValidationResult.FAIL
    assert len(errors) > 0
    assert "end_offset" in errors[0].lower() or "start_offset" in errors[0].lower()


def test_parse_triples_success():
    """Test parsing valid data into OntologyTriple objects."""
    data = {
        "triples": [
            {
                "subject": "haccp_system",
                "subject_class": "Procedure",
                "predicate": "governedBy",
                "object": "food_safety_policy",
                "object_class": "Policy",
                "confidence": 0.9,
                "evidence_span": {
                    "chunk_id": "chunk_1",
                    "start_offset": 10,
                    "end_offset": 50,
                    "text_snippet": "HACCP system governed by food safety policy",
                },
            }
        ]
    }

    triples = parse_triples(data)
    assert len(triples) == 1

    triple = triples[0]
    assert triple.subject == "haccp_system"
    assert triple.subject_class == OntologyClass.PROCEDURE
    assert triple.predicate == OntologyPredicate.GOVERNED_BY
    assert triple.object == "food_safety_policy"
    assert triple.object_class == OntologyClass.POLICY
    assert triple.confidence == 0.9
    assert triple.evidence_span.chunk_id == "chunk_1"
    assert triple.evidence_span.start_offset == 10
    assert triple.evidence_span.end_offset == 50


def test_ontology_triple_roundtrip():
    """Test OntologyTriple serialization/deserialization."""
    evidence = EvidenceSpan(
        chunk_id="chunk_1",
        start_offset=10,
        end_offset=50,
        text_snippet="test snippet",
    )

    triple = OntologyTriple(
        subject="test_subject",
        subject_class=OntologyClass.CONCEPT,
        predicate=OntologyPredicate.HAS_DOMAIN,
        object="test_object",
        object_class=OntologyClass.CONCEPT,
        confidence=0.85,
        evidence_span=evidence,
    )

    # Serialize
    data = triple.to_dict()

    # Deserialize
    triple2 = OntologyTriple.from_dict(data)

    assert triple2.subject == triple.subject
    assert triple2.subject_class == triple.subject_class
    assert triple2.predicate == triple.predicate
    assert triple2.object == triple.object
    assert triple2.object_class == triple.object_class
    assert triple2.confidence == triple.confidence
    assert triple2.evidence_span.chunk_id == evidence.chunk_id


# --- Mapping Client Tests ---


def test_mapping_client_success_first_attempt():
    """Test successful mapping on first attempt."""
    # Mock LLM provider
    mock_llm = Mock()
    mock_llm.generate.return_value = json.dumps(
        {
            "triples": [
                {
                    "subject": "haccp",
                    "subject_class": "Procedure",
                    "predicate": "governedBy",
                    "object": "policy",
                    "object_class": "Policy",
                    "confidence": 0.9,
                    "evidence_span": {
                        "chunk_id": "chunk_1",
                        "start_offset": 10,
                        "end_offset": 50,
                        "text_snippet": "text",
                    },
                }
            ]
        }
    )

    # Mock prompt manager
    mock_pm = Mock()
    mock_pm.get.return_value = "system prompt"
    mock_pm.render.return_value = "user prompt"

    client = OntologyMappingClient(llm=mock_llm, prompt_manager=mock_pm)
    result = client.map_chunk_to_triples("chunk_1", "test text")

    assert result is not None
    assert result.metrics.final_result == MappingResult.SUCCESS
    assert result.metrics.parse_attempts == 1
    assert result.metrics.schema_validation_attempts == 1
    assert len(result.triples) == 1


def test_mapping_client_parse_retry_then_success():
    """Test parse retry logic (fail once, succeed on retry)."""
    mock_llm = Mock()

    # First call returns invalid JSON, second call returns valid JSON
    mock_llm.generate.side_effect = [
        "invalid json {{{",  # Parse fail
        json.dumps(
            {
                "triples": [
                    {
                        "subject": "haccp",
                        "subject_class": "Procedure",
                        "predicate": "governedBy",
                        "object": "policy",
                        "object_class": "Policy",
                        "confidence": 0.9,
                        "evidence_span": {
                            "chunk_id": "chunk_1",
                            "start_offset": 10,
                            "end_offset": 50,
                            "text_snippet": "text",
                        },
                    }
                ]
            }
        ),  # Parse success
    ]

    mock_pm = Mock()
    mock_pm.get.return_value = "system prompt"
    mock_pm.render.return_value = "user prompt"

    client = OntologyMappingClient(llm=mock_llm, prompt_manager=mock_pm)
    result = client.map_chunk_to_triples("chunk_1", "test text")

    assert result is not None
    assert result.metrics.final_result == MappingResult.SUCCESS
    assert result.metrics.parse_attempts == 2
    assert mock_llm.generate.call_count == 2


def test_mapping_client_parse_reject_after_max_retries():
    """Test parse reject after MAX_PARSE_RETRIES."""
    mock_llm = Mock()
    mock_llm.generate.return_value = "invalid json {{{"  # Always invalid

    mock_pm = Mock()
    mock_pm.get.return_value = "system prompt"
    mock_pm.render.return_value = "user prompt"

    client = OntologyMappingClient(llm=mock_llm, prompt_manager=mock_pm)
    result = client.map_chunk_to_triples("chunk_1", "test text")

    assert result is None  # Rejected
    assert mock_llm.generate.call_count == MAX_PARSE_RETRIES


def test_mapping_client_schema_retry_then_success():
    """Test schema validation retry logic (fail once, succeed on retry)."""
    mock_llm = Mock()

    # First call returns invalid schema, second call returns valid schema
    mock_llm.generate.side_effect = [
        json.dumps(
            {
                "triples": [
                    {
                        "subject": "haccp",
                        "subject_class": "InvalidClass",  # Schema fail
                        "predicate": "governedBy",
                        "object": "policy",
                        "object_class": "Policy",
                        "confidence": 0.9,
                        "evidence_span": {
                            "chunk_id": "chunk_1",
                            "start_offset": 10,
                            "end_offset": 50,
                            "text_snippet": "text",
                        },
                    }
                ]
            }
        ),
        json.dumps(
            {
                "triples": [
                    {
                        "subject": "haccp",
                        "subject_class": "Procedure",  # Schema success
                        "predicate": "governedBy",
                        "object": "policy",
                        "object_class": "Policy",
                        "confidence": 0.9,
                        "evidence_span": {
                            "chunk_id": "chunk_1",
                            "start_offset": 10,
                            "end_offset": 50,
                            "text_snippet": "text",
                        },
                    }
                ]
            }
        ),
    ]

    mock_pm = Mock()
    mock_pm.get.return_value = "system prompt"
    mock_pm.render.return_value = "user prompt"

    client = OntologyMappingClient(llm=mock_llm, prompt_manager=mock_pm)
    result = client.map_chunk_to_triples("chunk_1", "test text")

    assert result is not None
    assert result.metrics.final_result == MappingResult.SUCCESS
    assert result.metrics.schema_validation_attempts == 2


def test_mapping_client_schema_reject_after_max_retries():
    """Test schema reject after MAX_SCHEMA_RETRIES."""
    mock_llm = Mock()
    mock_llm.generate.return_value = json.dumps(
        {
            "triples": [
                {
                    "subject": "haccp",
                    "subject_class": "InvalidClass",  # Always invalid
                    "predicate": "governedBy",
                    "object": "policy",
                    "object_class": "Policy",
                    "confidence": 0.9,
                    "evidence_span": {
                        "chunk_id": "chunk_1",
                        "start_offset": 10,
                        "end_offset": 50,
                        "text_snippet": "text",
                    },
                }
            ]
        }
    )

    mock_pm = Mock()
    mock_pm.get.return_value = "system prompt"
    mock_pm.render.return_value = "user prompt"

    client = OntologyMappingClient(llm=mock_llm, prompt_manager=mock_pm)
    result = client.map_chunk_to_triples("chunk_1", "test text")

    assert result is None  # Rejected
    # Initial call (1) + schema retry call (1) = 2 total LLM calls
    assert mock_llm.generate.call_count == MAX_SCHEMA_RETRIES


def test_mapping_client_llm_error():
    """Test LLM error handling."""
    mock_llm = Mock()
    mock_llm.generate.side_effect = Exception("API error")

    mock_pm = Mock()
    mock_pm.get.return_value = "system prompt"
    mock_pm.render.return_value = "user prompt"

    client = OntologyMappingClient(llm=mock_llm, prompt_manager=mock_pm)
    result = client.map_chunk_to_triples("chunk_1", "test text")

    assert result is None
    # Should not retry on unexpected errors
    assert mock_llm.generate.call_count == 1


def test_mapping_client_empty_triples_success():
    """Test successful mapping with empty triples array."""
    mock_llm = Mock()
    mock_llm.generate.return_value = json.dumps({"triples": []})

    mock_pm = Mock()
    mock_pm.get.return_value = "system prompt"
    mock_pm.render.return_value = "user prompt"

    client = OntologyMappingClient(llm=mock_llm, prompt_manager=mock_pm)
    result = client.map_chunk_to_triples("chunk_1", "test text")

    assert result is not None
    assert result.metrics.final_result == MappingResult.SUCCESS
    assert len(result.triples) == 0
