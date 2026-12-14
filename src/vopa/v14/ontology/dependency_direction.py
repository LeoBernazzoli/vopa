"""Directionality checker for prerequisiteOf triples.

Validates that prerequisiteOf(A, B) triples have evidence of directional
dependency: A must be completed/known BEFORE B.
"""

from .constants import OntologyPredicate
from .schema import OntologyTriple

# Directional keywords that indicate A comes before B
FORWARD_KEYWORDS_IT = [
    "prerequisito di",
    "prerequisito per",
    "prima di",
    "necessario per",
    "propedeutico a",
    "propedeutico per",
    "deve precedere",
    "è necessario conoscere",
    "richiede la conoscenza di",
    "prima è necessario",
    "fondamentale per",
]

FORWARD_KEYWORDS_EN = [
    "prerequisite of",
    "prerequisite for",
    "before",
    "required before",
    "required for",
    "must precede",
    "necessary for",
    "prior to",
    "foundation for",
]

# Keywords that suggest reverse direction (B before A)
REVERSE_KEYWORDS_IT = [
    "dopo",
    "successivo a",
    "segue",
    "si basa su",
    "conseguente a",
    "deriva da",
]

REVERSE_KEYWORDS_EN = [
    "after",
    "follows",
    "subsequent to",
    "builds on",
    "derived from",
    "based on",
]

ALL_FORWARD = FORWARD_KEYWORDS_IT + FORWARD_KEYWORDS_EN
ALL_REVERSE = REVERSE_KEYWORDS_IT + REVERSE_KEYWORDS_EN


def check_prerequisite_direction(triple: OntologyTriple) -> tuple[bool, str]:
    """Check if a prerequisiteOf triple has valid directionality evidence.

    Args:
        triple: The OntologyTriple to check (must be prerequisiteOf).

    Returns:
        Tuple of (is_valid, reason_code):
        - (True, "") if valid
        - (False, "PF_PREREQ_NO_DIRECTION") if no directional language found
        - (False, "PF_PREREQ_REVERSED") if reverse direction detected
    """
    if triple.predicate != OntologyPredicate.PREREQUISITE_OF:
        return True, ""

    evidence_text = triple.evidence_span.text_snippet.lower() if triple.evidence_span else ""

    if not evidence_text:
        return False, "PF_PREREQ_NO_DIRECTION"

    # Check for forward directional keywords
    has_forward = any(kw in evidence_text for kw in ALL_FORWARD)

    # Check for reverse directional keywords
    has_reverse = any(kw in evidence_text for kw in ALL_REVERSE)

    if has_reverse and not has_forward:
        return False, "PF_PREREQ_REVERSED"

    if not has_forward and not has_reverse:
        return False, "PF_PREREQ_NO_DIRECTION"

    return True, ""
