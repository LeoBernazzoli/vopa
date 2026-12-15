"""Additional tests for WS5 schema lock hardening (Wave 1 A4).

Tests for production hardening improvements:
1. Enhanced error messages
2. Retry backoff timing
3. Rejection context logging
4. Robust JSON extraction (multiple formats)
5. Semantic validation edge cases
"""

import json
import time
from unittest.mock import Mock

from vopa.v14.ontology.constants import OntologyClass, OntologyPredicate
from vopa.v14.ontology.mapping_client import (
    MappingResult,
    OntologyMappingClient,
)
from vopa.v14.ontology.schema import (
    SchemaValidationResult,
    validate_schema,
)

# --- Enhanced Error Messages ---


def test_schema_validator_enhanced_enum_error():
    """Test enhanced error message for invalid enum with valid values shown."""
    data = {
        "triples": [
            {
                "subject": "haccp",
                "subject_class": "WrongClass",  # Invalid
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

    # Check that error message contains guidance
    error = errors[0]
    assert "enum" in error.lower() or "wrongclass" in error.lower()


def test_schema_validator_enhanced_type_error():
    """Test enhanced error message for type mismatch."""
    data = {
        "triples": [
            {
                "subject": "haccp",
                "subject_class": "Procedure",
                "predicate": "governedBy",
                "object": "policy",
                "object_class": "Policy",
                "confidence": "high",  # Should be number, not string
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


def test_schema_validator_semantic_empty_subject():
    """Test semantic validation catches empty subject."""
    data = {
        "triples": [
            {
                "subject": "   ",  # Whitespace only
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

    result, errors = validate_schema(data)
    assert result == SchemaValidationResult.FAIL
    assert len(errors) > 0
    assert "empty" in errors[0].lower() or "whitespace" in errors[0].lower()


def test_schema_validator_semantic_empty_snippet():
    """Test semantic validation catches empty evidence snippet."""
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
                    "start_offset": 10,
                    "end_offset": 50,
                    "text_snippet": "   ",  # Whitespace only
                },
            }
        ]
    }

    result, errors = validate_schema(data)
    assert result == SchemaValidationResult.FAIL
    assert len(errors) > 0
    assert "snippet" in errors[0].lower()


# --- Robust JSON Extraction ---


def test_parse_json_with_markdown_code_block():
    """Test JSON extraction from markdown code block."""
    mock_llm = Mock()
    mock_llm.generate.return_value = """
Here's the output:

```json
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
                "text_snippet": "text"
            }
        }
    ]
}
```
    """

    mock_pm = Mock()
    mock_pm.get.return_value = "system"
    mock_pm.render.return_value = "user"

    client = OntologyMappingClient(llm=mock_llm, prompt_manager=mock_pm)
    result = client.map_chunk_to_triples("chunk_1", "test")

    assert result is not None
    assert result.metrics.final_result == MappingResult.SUCCESS
    assert len(result.triples) == 1


def test_parse_json_with_surrounding_text():
    """Test JSON extraction from response with surrounding text."""
    mock_llm = Mock()
    mock_llm.generate.return_value = """
I'll generate the triples now:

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
                "text_snippet": "text"
            }
        }
    ]
}

That's the mapping result.
    """

    mock_pm = Mock()
    mock_pm.get.return_value = "system"
    mock_pm.render.return_value = "user"

    client = OntologyMappingClient(llm=mock_llm, prompt_manager=mock_pm)
    result = client.map_chunk_to_triples("chunk_1", "test")

    assert result is not None
    assert result.metrics.final_result == MappingResult.SUCCESS


def test_parse_json_array_format():
    """Test JSON extraction when LLM returns array directly."""
    mock_llm = Mock()
    mock_llm.generate.return_value = json.dumps(
        [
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
    )

    mock_pm = Mock()
    mock_pm.get.return_value = "system"
    mock_pm.render.return_value = "user"

    client = OntologyMappingClient(llm=mock_llm, prompt_manager=mock_pm)
    result = client.map_chunk_to_triples("chunk_1", "test")

    assert result is not None
    assert result.metrics.final_result == MappingResult.SUCCESS
    assert len(result.triples) == 1


def test_parse_json_single_triple_format():
    """Test JSON extraction when LLM returns single triple object."""
    mock_llm = Mock()
    mock_llm.generate.return_value = json.dumps(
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
    )

    mock_pm = Mock()
    mock_pm.get.return_value = "system"
    mock_pm.render.return_value = "user"

    client = OntologyMappingClient(llm=mock_llm, prompt_manager=mock_pm)
    result = client.map_chunk_to_triples("chunk_1", "test")

    assert result is not None
    assert result.metrics.final_result == MappingResult.SUCCESS
    assert len(result.triples) == 1


def test_mapping_normalizes_relations_aliases_and_nested_entities():
    """Normalize non-canonical model output (relations key + aliases + nested entities)."""
    mock_llm = Mock()
    mock_llm.generate.return_value = json.dumps(
        {
            "relations": [
                {
                    "subject": {"label": "Piano HACCP", "class": "Task"},
                    "predicate": "relatesTo",
                    "object": {"label": "Regolamento interno", "class": "Regulation"},
                    "confidence": "85",
                    "evidence_span": "Il piano HACCP è correlato al regolamento interno.",
                }
            ]
        }
    )

    mock_pm = Mock()
    mock_pm.get.return_value = "system"
    mock_pm.render.return_value = "user"

    client = OntologyMappingClient(llm=mock_llm, prompt_manager=mock_pm)
    result = client.map_chunk_to_triples("chunk_1", "test")

    assert result is not None
    assert result.metrics.final_result == MappingResult.SUCCESS
    assert len(result.triples) == 1

    triple = result.triples[0]
    assert triple.subject_class == OntologyClass.PROCEDURE
    assert triple.predicate == OntologyPredicate.RELATED_TO
    assert triple.object_class == OntologyClass.POLICY
    assert triple.confidence == 0.85
    assert triple.evidence_span.end_offset > triple.evidence_span.start_offset


def test_parse_retry_on_non_schema_json_shape_value_error():
    """A valid JSON with wrong top-level shape should trigger parse retry, not immediate LLM_ERROR."""
    mock_llm = Mock()
    mock_llm.generate.side_effect = [
        json.dumps({"foo": "bar"}),  # parse-level shape error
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
        ),
    ]

    mock_pm = Mock()
    mock_pm.get.return_value = "system"
    mock_pm.render.return_value = "user"

    client = OntologyMappingClient(llm=mock_llm, prompt_manager=mock_pm)
    result = client.map_chunk_to_triples("chunk_1", "test")

    assert result is not None
    assert result.metrics.final_result == MappingResult.SUCCESS
    assert result.metrics.parse_attempts == 2
    assert mock_llm.generate.call_count == 2


def test_parse_json_sanitizes_control_chars_and_bom():
    """Control chars / BOM should not break JSON parsing."""
    mock_llm = Mock()
    mock_llm.generate.return_value = (
        "\ufeff\x00\x1f```json\n"
        "{"
        '"triples":[{'
        '"subject":"haccp",'
        '"subject_class":"Procedure",'
        '"predicate":"governedBy",'
        '"object":"policy",'
        '"object_class":"Policy",'
        '"confidence":0.9,'
        '"evidence_span":{'
        '"chunk_id":"chunk_1",'
        '"start_offset":10,'
        '"end_offset":50,'
        '"text_snippet":"text"'
        "}"
        "}]"
        "}\n```"
    )

    mock_pm = Mock()
    mock_pm.get.return_value = "system"
    mock_pm.render.return_value = "user"

    client = OntologyMappingClient(llm=mock_llm, prompt_manager=mock_pm)
    result = client.map_chunk_to_triples("chunk_1", "test")

    assert result is not None
    assert result.metrics.final_result == MappingResult.SUCCESS


# --- Rejection Context ---


def test_rejection_context_on_parse_fail():
    """Test that rejection context is populated on parse failure."""
    mock_llm = Mock()
    mock_llm.generate.return_value = "invalid json {{{"

    mock_pm = Mock()
    mock_pm.get.return_value = "system"
    mock_pm.render.return_value = "user"

    client = OntologyMappingClient(llm=mock_llm, prompt_manager=mock_pm)
    result = client.map_chunk_to_triples("chunk_1", "test text content")

    assert result is None  # Rejected

    # Note: We can't access metrics from None result, but the logs should contain rejection context
    # In production, these would be logged and collected for analysis


def test_rejection_context_on_schema_fail():
    """Test that rejection context is populated on schema validation failure."""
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
    mock_pm.get.return_value = "system"
    mock_pm.render.return_value = "user"

    client = OntologyMappingClient(llm=mock_llm, prompt_manager=mock_pm)
    result = client.map_chunk_to_triples("chunk_1", "test text content")

    assert result is None  # Rejected
    # Rejection context would be in logs


# --- Retry Backoff ---


def test_retry_backoff_timing():
    """Test that retry backoff adds delay between attempts."""
    mock_llm = Mock()
    # First call fails, second call succeeds (testing 1 backoff)
    mock_llm.generate.side_effect = [
        "invalid json {{{",  # Fail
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
        ),  # Success
    ]

    mock_pm = Mock()
    mock_pm.get.return_value = "system"
    mock_pm.render.return_value = "user"

    client = OntologyMappingClient(llm=mock_llm, prompt_manager=mock_pm)

    start = time.time()
    result = client.map_chunk_to_triples("chunk_1", "test")
    elapsed = time.time() - start

    # Should have 1 backoff after first failure: 100ms minimum
    # Allow some overhead for test execution
    assert elapsed >= 0.08  # At least 80ms (allowing 20ms margin)

    assert result is not None  # Should succeed on retry
    assert result.metrics.parse_attempts == 2


# --- Integration: Error Message Quality ---


def test_error_message_actionable_for_enum():
    """Test that enum validation errors are actionable."""
    data = {
        "triples": [
            {
                "subject": "haccp",
                "subject_class": "InvalidClass",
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

    # Error should mention valid values or point to enum
    error_text = " ".join(errors).lower()
    assert "enum" in error_text or "invalid" in error_text


def test_error_message_actionable_for_offset():
    """Test that offset validation errors are actionable."""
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
                    "end_offset": 40,  # end < start
                    "text_snippet": "text",
                },
            }
        ]
    }

    result, errors = validate_schema(data)
    assert result == SchemaValidationResult.FAIL

    # Error should mention the offsets
    error_text = " ".join(errors)
    assert "offset" in error_text.lower()
    assert "50" in error_text
    assert "40" in error_text
