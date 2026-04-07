"""JSON schema definitions for ontology mapping output.

This module enforces strict JSON structure for LLM output before SHACL validation.
All mapping output must pass schema validation before entering the SHACL pipeline.

Key requirements:
- 100% JSON compliance (no free text allowed)
- Enum enforcement for class and predicate
- evidence_span field mandatory
- Parse retry: max 2 attempts
- Schema validation retry: max 2 attempts
- Reject protocol on final failure

Production hardening (WS5 Wave 1 A4):
- Enhanced validation error messages with field paths
- Semantic validation for evidence spans and confidence
- Actionable error guidance for LLM retry

URI encoding fix (WS5 Wave 3 urgent):
- URI-safe encoding for entity names (spaces → underscores)
- Ensures SHACL validation compatibility
"""

import json
import logging
import re
from dataclasses import dataclass
from enum import Enum
from typing import Any

from jsonschema import Draft7Validator, ValidationError
from rdflib import Graph, Namespace, RDF, URIRef, Literal

from .constants import OntologyClass, OntologyPredicate

logger = logging.getLogger(__name__)

# VOPA ontology namespace
VOPA = Namespace("http://vopa.ai/ontology/v1#")


class SchemaValidationResult(str, Enum):
    """Result of schema validation."""

    PASS = "pass"
    FAIL = "fail"


@dataclass
class EvidenceSpan:
    """Evidence span linking triple to source text."""

    chunk_id: str
    start_offset: int
    end_offset: int
    text_snippet: str


@dataclass
class OntologyTriple:
    """A single ontology triple extracted from text.

    Must pass schema validation before SHACL validation.
    """

    subject: str  # Entity ID or URI
    subject_class: OntologyClass
    predicate: OntologyPredicate
    object: str  # Entity ID or URI
    object_class: OntologyClass
    confidence: float  # 0.0-1.0
    evidence_span: EvidenceSpan

    def to_dict(self) -> dict[str, Any]:
        """Serialize to dict for JSON output."""
        return {
            "subject": self.subject,
            "subject_class": self.subject_class.value,
            "predicate": self.predicate.value,
            "object": self.object,
            "object_class": self.object_class.value,
            "confidence": self.confidence,
            "evidence_span": {
                "chunk_id": self.evidence_span.chunk_id,
                "start_offset": self.evidence_span.start_offset,
                "end_offset": self.evidence_span.end_offset,
                "text_snippet": self.evidence_span.text_snippet,
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "OntologyTriple":
        """Deserialize from dict."""
        evidence = EvidenceSpan(
            chunk_id=data["evidence_span"]["chunk_id"],
            start_offset=data["evidence_span"]["start_offset"],
            end_offset=data["evidence_span"]["end_offset"],
            text_snippet=data["evidence_span"]["text_snippet"],
        )
        return cls(
            subject=data["subject"],
            subject_class=OntologyClass(data["subject_class"]),
            predicate=OntologyPredicate(data["predicate"]),
            object=data["object"],
            object_class=OntologyClass(data["object_class"]),
            confidence=data["confidence"],
            evidence_span=evidence,
        )


# JSON Schema for ontology mapping output
ONTOLOGY_MAPPING_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "properties": {
        "triples": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "subject": {"type": "string", "minLength": 1},
                    "subject_class": {
                        "type": "string",
                        "enum": [c.value for c in OntologyClass],
                    },
                    "predicate": {
                        "type": "string",
                        "enum": [p.value for p in OntologyPredicate],
                    },
                    "object": {"type": "string", "minLength": 1},
                    "object_class": {
                        "type": "string",
                        "enum": [c.value for c in OntologyClass],
                    },
                    "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                    "evidence_span": {
                        "type": "object",
                        "properties": {
                            "chunk_id": {"type": "string", "minLength": 1},
                            "start_offset": {"type": "integer", "minimum": 0},
                            "end_offset": {"type": "integer", "minimum": 0},
                            "text_snippet": {"type": "string", "minLength": 1},
                        },
                        "required": ["chunk_id", "start_offset", "end_offset", "text_snippet"],
                        "additionalProperties": False,
                    },
                },
                "required": [
                    "subject",
                    "subject_class",
                    "predicate",
                    "object",
                    "object_class",
                    "confidence",
                    "evidence_span",
                ],
                "additionalProperties": False,
            },
        },
    },
    "required": ["triples"],
    "additionalProperties": False,
}


class SchemaValidator:
    """Validates LLM output against JSON schema."""

    def __init__(self) -> None:
        self.validator = Draft7Validator(ONTOLOGY_MAPPING_SCHEMA)

    def validate(self, data: dict[str, Any]) -> tuple[SchemaValidationResult, list[str]]:
        """Validate data against schema.

        Returns:
            (result, errors) where result is PASS or FAIL,
            and errors is a list of validation error messages.
        """
        errors: list[str] = []

        # Validate against JSON schema
        for error in self.validator.iter_errors(data):
            errors.append(self._format_error(error))

        if errors:
            return SchemaValidationResult.FAIL, errors

        # Additional semantic validation
        try:
            self._validate_semantics(data)
        except ValueError as e:
            errors.append(str(e))
            return SchemaValidationResult.FAIL, errors

        return SchemaValidationResult.PASS, []

    def _format_error(self, error: ValidationError) -> str:
        """Format a validation error message with enhanced context.

        Args:
            error: ValidationError from jsonschema validation.

        Returns:
            Human-readable error message with field path and guidance.
        """
        path = ".".join(str(p) for p in error.path) if error.path else "root"

        # Extract field name for better error messages
        field_name = error.path[-1] if error.path else "root"

        # Add context based on error type
        if error.validator == "enum":
            # Show valid enum values
            valid_values = error.validator_value
            return (
                f"{path}: Invalid enum value. "
                f"Got {error.instance!r}, expected one of {valid_values}"
            )
        elif error.validator == "required":
            # Show which field is missing
            missing_field = error.message.split("'")[1] if "'" in error.message else "unknown"
            return f"{path}: Missing required field: {missing_field!r}"
        elif error.validator in ("minimum", "maximum"):
            # Show valid range
            return f"{path}: {error.message}. Value: {error.instance}"
        elif error.validator == "type":
            # Show expected vs actual type
            expected = error.validator_value
            actual = type(error.instance).__name__
            return f"{path}: Type mismatch. Expected {expected}, got {actual}"
        else:
            # Default message
            return f"{path}: {error.message}"

    def _validate_semantics(self, data: dict[str, Any]) -> None:
        """Perform semantic validation beyond JSON schema.

        This catches logical errors that JSON schema cannot express,
        providing actionable error messages for LLM retry.

        Raises:
            ValueError: If semantic validation fails with detailed context.
        """
        triples = data.get("triples", [])

        for i, triple in enumerate(triples):
            # Validate evidence span offsets
            evidence = triple.get("evidence_span", {})
            start = evidence.get("start_offset", 0)
            end = evidence.get("end_offset", 0)

            if end <= start:
                raise ValueError(
                    f"Triple {i} (subject={triple.get('subject', 'unknown')}): "
                    f"evidence_span.end_offset ({end}) must be > start_offset ({start}). "
                    f"The span should cover actual text in the chunk."
                )

            # Validate confidence range (redundant with schema but explicit)
            confidence = triple.get("confidence", 0.0)
            if not (0.0 <= confidence <= 1.0):
                raise ValueError(
                    f"Triple {i} (subject={triple.get('subject', 'unknown')}): "
                    f"confidence ({confidence}) must be in range [0.0, 1.0]. "
                    f"Use 0.0 for low confidence, 1.0 for high confidence."
                )

            # Validate that strings are non-empty (additional check beyond minLength)
            for field in ["subject", "object"]:
                value = triple.get(field, "")
                if isinstance(value, str) and not value.strip():
                    raise ValueError(
                        f"Triple {i}: {field} cannot be empty or whitespace-only. "
                        f"Provide a meaningful identifier."
                    )

            # Validate evidence text snippet is non-empty
            snippet = evidence.get("text_snippet", "")
            if isinstance(snippet, str) and not snippet.strip():
                raise ValueError(
                    f"Triple {i} (subject={triple.get('subject', 'unknown')}): "
                    f"evidence_span.text_snippet cannot be empty. "
                    f"Provide the actual text that supports this triple."
                )


def validate_schema(data: dict[str, Any]) -> tuple[SchemaValidationResult, list[str]]:
    """Convenience function to validate data against ontology schema.

    Args:
        data: Dict with "triples" key containing list of triple dicts.

    Returns:
        (result, errors) tuple.
    """
    validator = SchemaValidator()
    return validator.validate(data)


def parse_triples(data: dict[str, Any]) -> list[OntologyTriple]:
    """Parse validated data into OntologyTriple objects.

    Args:
        data: Dict that has already passed schema validation.

    Returns:
        List of OntologyTriple objects.

    Raises:
        ValueError: If data is invalid (should not happen after validation).
    """
    triples: list[OntologyTriple] = []

    for triple_data in data.get("triples", []):
        triple = OntologyTriple.from_dict(triple_data)
        triples.append(triple)

    return triples


def _make_uri_safe(name: str) -> str:
    """Convert entity name to URI-safe fragment identifier.

    Strategy: Replace spaces and special characters with underscores.
    This ensures valid URIs for SHACL validation.

    Examples:
        "version history" → "version_history"
        "Master branch" → "Master_branch"
        "git init" → "git_init"
        "API (v2)" → "API__v2_"

    Args:
        name: Original entity name (may contain spaces/special chars).

    Returns:
        URI-safe identifier.
    """
    # Replace spaces with underscores
    safe_name = name.replace(" ", "_")

    # Replace other non-alphanumeric characters (except underscore) with underscore
    safe_name = re.sub(r"[^a-zA-Z0-9_]", "_", safe_name)

    # Collapse multiple underscores to single
    safe_name = re.sub(r"_+", "_", safe_name)

    # Strip leading/trailing underscores
    safe_name = safe_name.strip("_")

    # Ensure non-empty (fallback to original if all chars were special)
    if not safe_name:
        safe_name = "entity_" + str(hash(name))[:8]

    return safe_name


def triples_to_graph(triples: list[OntologyTriple]) -> Graph:
    """Convert OntologyTriple objects to an RDF graph.

    Args:
        triples: List of OntologyTriple objects.

    Returns:
        RDF Graph with triples encoded using VOPA ontology namespace.

    Note:
        Entity names are converted to URI-safe identifiers (spaces → underscores)
        to ensure SHACL validation compatibility. Required SHACL properties
        (label, evidenceSpan) are added for each entity.
    """
    from rdflib import XSD

    graph = Graph()
    graph.bind("vopa", VOPA)

    for triple in triples:
        # Create URIRefs for subject and object with URI-safe encoding
        subject_safe = _make_uri_safe(triple.subject)
        object_safe = _make_uri_safe(triple.object)

        subject_uri = URIRef(f"{VOPA}{subject_safe}")
        object_uri = URIRef(f"{VOPA}{object_safe}")
        predicate_uri = URIRef(f"{VOPA}{triple.predicate.value}")

        # Add type assertions for subject and object
        graph.add((subject_uri, RDF.type, URIRef(f"{VOPA}{triple.subject_class.value}")))
        graph.add((object_uri, RDF.type, URIRef(f"{VOPA}{triple.object_class.value}")))

        # Add the main triple
        graph.add((subject_uri, predicate_uri, object_uri))

        # Add vopa:label (required by SHACL BC1)
        label_uri = URIRef(f"{VOPA}label")
        graph.add((subject_uri, label_uri, Literal(triple.subject, datatype=XSD.string)))
        graph.add((object_uri, label_uri, Literal(triple.object, datatype=XSD.string)))

        # Add vopa:evidenceSpan (required by SHACL BC2)
        evidence_uri = URIRef(f"{VOPA}evidenceSpan")
        chunk_id_safe = _make_uri_safe(triple.evidence_span.chunk_id)
        evidence_str = f"{chunk_id_safe}:{chunk_id_safe}:{triple.evidence_span.start_offset}-{triple.evidence_span.end_offset}"
        graph.add((subject_uri, evidence_uri, Literal(evidence_str, datatype=XSD.string)))
        graph.add((object_uri, evidence_uri, Literal(evidence_str, datatype=XSD.string)))

        # Add confidence as typed literal (required by SHACL BC3)
        if triple.confidence is not None:
            confidence_uri = URIRef(f"{VOPA}confidence")
            graph.add((subject_uri, confidence_uri, Literal(float(triple.confidence), datatype=XSD.float)))

    return graph
