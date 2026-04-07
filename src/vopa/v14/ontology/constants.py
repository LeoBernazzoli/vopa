"""Ontology vocabulary constants for WS5 Phase 1.

This module defines the enum values for classes and predicates that must be
enforced in the JSON schema-locked mapping pipeline.

NOTE: These enums will be synchronized with seed_ontology.ttl once available.
For now, we define reasonable defaults based on V14 entity types and relations.
"""

from enum import Enum


class OntologyClass(str, Enum):
    """Ontology classes (target: 9 classes per master plan)."""

    CONCEPT = "Concept"
    PROCEDURE = "Procedure"
    TERM = "Term"
    ROLE = "Role"
    TOOL = "Tool"
    POLICY = "Policy"
    METRIC = "Metric"
    REFERENCE = "Reference"
    SKILL = "Skill"


class OntologyPredicate(str, Enum):
    """Ontology predicates/relations (target: 12 relations per master plan)."""

    # Core domain relations
    HAS_DOMAIN = "hasDomain"
    REQUIRES_SKILL = "requiresSkill"
    ASSESSED_BY = "assessedBy"
    AT_LEVEL = "atLevel"

    # Structural relations
    PART_OF = "partOf"
    PREREQUISITE_OF = "prerequisiteOf"

    # Association relations
    USES_TOOL = "usesTool"
    GOVERNED_BY = "governedBy"
    MEASURED_BY = "measuredBy"
    RELATED_TO = "relatedTo"

    # Role relations
    PERFORMED_BY = "performedBy"
    HAS_RESPONSIBILITY = "hasResponsibility"


# Namespace prefix for VOPA ontology
VOPA_NS = "https://vopa.ai/ontology/v1#"

# Predicate constraints (which subject/object classes are allowed)
PREDICATE_CONSTRAINTS = {
    OntologyPredicate.HAS_DOMAIN: {
        "subject_classes": [OntologyClass.CONCEPT, OntologyClass.PROCEDURE, OntologyClass.TERM],
        "object_classes": [OntologyClass.CONCEPT],
    },
    OntologyPredicate.REQUIRES_SKILL: {
        "subject_classes": [OntologyClass.PROCEDURE, OntologyClass.ROLE],
        "object_classes": [OntologyClass.SKILL],
    },
    OntologyPredicate.ASSESSED_BY: {
        "subject_classes": [OntologyClass.SKILL, OntologyClass.CONCEPT],
        "object_classes": [OntologyClass.PROCEDURE],
    },
    OntologyPredicate.AT_LEVEL: {
        "subject_classes": [OntologyClass.SKILL, OntologyClass.CONCEPT],
        "object_classes": [OntologyClass.CONCEPT],  # Bloom level concept
    },
    OntologyPredicate.PART_OF: {
        "subject_classes": list(OntologyClass),
        "object_classes": list(OntologyClass),
    },
    OntologyPredicate.PREREQUISITE_OF: {
        "subject_classes": [OntologyClass.CONCEPT, OntologyClass.PROCEDURE, OntologyClass.SKILL],
        "object_classes": [OntologyClass.CONCEPT, OntologyClass.PROCEDURE, OntologyClass.SKILL],
    },
    OntologyPredicate.USES_TOOL: {
        "subject_classes": [OntologyClass.PROCEDURE, OntologyClass.ROLE],
        "object_classes": [OntologyClass.TOOL],
    },
    OntologyPredicate.GOVERNED_BY: {
        "subject_classes": [OntologyClass.PROCEDURE, OntologyClass.CONCEPT],
        "object_classes": [OntologyClass.POLICY],
    },
    OntologyPredicate.MEASURED_BY: {
        "subject_classes": [OntologyClass.PROCEDURE, OntologyClass.CONCEPT],
        "object_classes": [OntologyClass.METRIC],
    },
    OntologyPredicate.RELATED_TO: {
        "subject_classes": list(OntologyClass),
        "object_classes": list(OntologyClass),
    },
    OntologyPredicate.PERFORMED_BY: {
        "subject_classes": [OntologyClass.PROCEDURE],
        "object_classes": [OntologyClass.ROLE],
    },
    OntologyPredicate.HAS_RESPONSIBILITY: {
        "subject_classes": [OntologyClass.ROLE],
        "object_classes": [OntologyClass.PROCEDURE, OntologyClass.CONCEPT],
    },
}
