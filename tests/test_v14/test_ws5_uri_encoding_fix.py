"""Tests for WS5 Wave 3 URI encoding fix.

Validates that entity names with spaces and special characters
are converted to URI-safe identifiers for SHACL compatibility.

Critical for: A9 smoke test re-run after URI encoding fix.
"""

import pytest
from rdflib import URIRef

from vopa.v14.ontology.schema import (
    _make_uri_safe,
    triples_to_graph,
    OntologyTriple,
    EvidenceSpan,
)
from vopa.v14.ontology.constants import OntologyClass, OntologyPredicate


# --- URI Safety Conversion Tests ---


def test_make_uri_safe_spaces():
    """Test that spaces are converted to underscores."""
    assert _make_uri_safe("version history") == "version_history"
    assert _make_uri_safe("Master branch") == "Master_branch"
    assert _make_uri_safe("git init") == "git_init"


def test_make_uri_safe_special_chars():
    """Test that special characters are converted to underscores."""
    assert _make_uri_safe("API (v2)") == "API_v2"
    assert _make_uri_safe("pull-request") == "pull_request"
    assert _make_uri_safe("user@email.com") == "user_email_com"


def test_make_uri_safe_multiple_spaces():
    """Test that multiple consecutive spaces collapse to single underscore."""
    assert _make_uri_safe("version  history") == "version_history"
    assert _make_uri_safe("git   init   command") == "git_init_command"


def test_make_uri_safe_leading_trailing():
    """Test that leading/trailing underscores are stripped."""
    assert _make_uri_safe(" version history ") == "version_history"
    assert _make_uri_safe("_internal_api_") == "internal_api"


def test_make_uri_safe_alphanumeric_preserved():
    """Test that alphanumeric and underscores are preserved."""
    assert _make_uri_safe("version_1_2_3") == "version_1_2_3"
    assert _make_uri_safe("APIv2") == "APIv2"
    assert _make_uri_safe("snake_case_name") == "snake_case_name"


def test_make_uri_safe_empty_fallback():
    """Test that all-special-char names get a fallback identifier."""
    result = _make_uri_safe("###")
    assert result.startswith("entity_")
    assert len(result) > 7  # entity_ + hash


def test_make_uri_safe_real_examples():
    """Test real examples from GitCoreConcepts.pdf that caused SHACL failures."""
    # Examples from smoke test
    assert _make_uri_safe("version history") == "version_history"
    assert _make_uri_safe("Master branch") == "Master_branch"
    assert _make_uri_safe("git init") == "git_init"
    assert _make_uri_safe("pull request") == "pull_request"
    assert _make_uri_safe("merge conflict") == "merge_conflict"


# --- triples_to_graph Integration Tests ---


def test_triples_to_graph_uri_encoding():
    """Test that triples_to_graph produces valid URIs."""
    evidence = EvidenceSpan(
        chunk_id="chunk_1",
        start_offset=10,
        end_offset=50,
        text_snippet="Version history is tracked by Git",
    )

    triple = OntologyTriple(
        subject="version history",  # Has space
        subject_class=OntologyClass.CONCEPT,
        predicate=OntologyPredicate.HAS_DOMAIN,
        object="git repository",  # Has space
        object_class=OntologyClass.CONCEPT,
        confidence=0.9,
        evidence_span=evidence,
    )

    graph = triples_to_graph([triple])

    # Check that URIs are valid (no spaces)
    uris = list(graph.subjects())
    for uri in uris:
        uri_str = str(uri)
        assert " " not in uri_str, f"URI contains space: {uri_str}"

    # Check that encoded URIs are present
    expected_subject = URIRef("http://vopa.ai/ontology/v1#version_history")
    expected_object = URIRef("http://vopa.ai/ontology/v1#git_repository")

    assert expected_subject in graph.subjects(), "Subject URI not found in graph"
    assert expected_object in graph.subjects(), "Object URI not found in graph"


def test_triples_to_graph_multiple_triples_with_spaces():
    """Test multiple triples with space-containing entity names."""
    evidence = EvidenceSpan(
        chunk_id="chunk_1",
        start_offset=10,
        end_offset=50,
        text_snippet="text",
    )

    triples = [
        OntologyTriple(
            subject="Master branch",
            subject_class=OntologyClass.CONCEPT,
            predicate=OntologyPredicate.PART_OF,
            object="git repository",
            object_class=OntologyClass.CONCEPT,
            confidence=0.9,
            evidence_span=evidence,
        ),
        OntologyTriple(
            subject="pull request",
            subject_class=OntologyClass.PROCEDURE,
            predicate=OntologyPredicate.RELATED_TO,
            object="merge conflict",
            object_class=OntologyClass.CONCEPT,
            confidence=0.85,
            evidence_span=evidence,
        ),
    ]

    graph = triples_to_graph(triples)

    # Verify no spaces in any URI
    for s, p, o in graph:
        for component in [s, p, o]:
            if isinstance(component, URIRef):
                assert " " not in str(component), f"Space in URI: {component}"

    # Verify expected encoded URIs exist
    expected_uris = [
        "http://vopa.ai/ontology/v1#Master_branch",
        "http://vopa.ai/ontology/v1#git_repository",
        "http://vopa.ai/ontology/v1#pull_request",
        "http://vopa.ai/ontology/v1#merge_conflict",
    ]

    graph_uri_strs = {str(uri) for uri in graph.subjects()}
    for expected in expected_uris:
        assert expected in graph_uri_strs, f"Expected URI not found: {expected}"


def test_triples_to_graph_special_chars():
    """Test that special characters are handled correctly."""
    evidence = EvidenceSpan(
        chunk_id="chunk_1",
        start_offset=10,
        end_offset=50,
        text_snippet="text",
    )

    triple = OntologyTriple(
        subject="API (v2.0)",
        subject_class=OntologyClass.TOOL,
        predicate=OntologyPredicate.USES_TOOL,
        object="REST endpoint",
        object_class=OntologyClass.CONCEPT,
        confidence=0.8,
        evidence_span=evidence,
    )

    graph = triples_to_graph([triple])

    # Verify no invalid characters in URIs
    for uri in graph.subjects():
        uri_str = str(uri)
        # URIs should not contain unencoded parentheses or spaces
        assert "(" not in uri_str and ")" not in uri_str and " " not in uri_str

    # Verify expected encoded URI
    expected_subject = URIRef("http://vopa.ai/ontology/v1#API_v2_0")
    assert expected_subject in graph.subjects()


def test_triples_to_graph_preserves_semantics():
    """Test that URI encoding preserves triple semantics (subject-predicate-object)."""
    evidence = EvidenceSpan(
        chunk_id="chunk_1",
        start_offset=10,
        end_offset=50,
        text_snippet="text",
    )

    triple = OntologyTriple(
        subject="version control",
        subject_class=OntologyClass.CONCEPT,
        predicate=OntologyPredicate.REQUIRES_SKILL,
        object="git expertise",
        object_class=OntologyClass.SKILL,
        confidence=0.9,
        evidence_span=evidence,
    )

    graph = triples_to_graph([triple])

    # Verify the triple exists with encoded URIs
    subject_uri = URIRef("http://vopa.ai/ontology/v1#version_control")
    predicate_uri = URIRef("http://vopa.ai/ontology/v1#requiresSkill")
    object_uri = URIRef("http://vopa.ai/ontology/v1#git_expertise")

    assert (subject_uri, predicate_uri, object_uri) in graph, "Triple not found in graph"


# --- Regression: Ensure Existing Tests Still Pass ---


def test_uri_encoding_backward_compatible():
    """Test that entities without spaces/special chars are unchanged."""
    assert _make_uri_safe("simple_name") == "simple_name"
    assert _make_uri_safe("CamelCase") == "CamelCase"
    assert _make_uri_safe("name123") == "name123"
