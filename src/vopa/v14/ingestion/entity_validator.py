"""Post-extraction entity validation and filtering.

Applies quality rules to filter noisy entities before they enter the CKB.
Zone-aware: can filter based on document layout zone metadata.
"""

import logging
import re
from typing import Any

logger = logging.getLogger(__name__)


class EntityValidator:
    """Validates and filters extracted entities.

    Rules:
    1. Name length: 2-80 characters
    2. Not all-uppercase if >3 words (likely a heading/title, not entity)
    3. Definition length: >= 10 characters (entities without definitions are low quality)
    4. Confidence threshold: >= 0.5
    5. Zone-aware: skip entities from FOOTNOTE/CAPTION zones
    6. Ghost entity detection (speculative definitions)
    7. Sentence fragments used as entity names
    8. Very short all-lowercase single-word entities
    9. Generic/tautological definitions
    10. Sentence-like entity names (6+ words with Italian verbs)
    11. (Confidence threshold raised to 0.5 — see Rule 4)
    12. Weak rationale patterns (entity not truly teachable)
    """

    def __init__(
        self,
        min_name_length: int = 2,
        max_name_length: int = 80,
        min_definition_length: int = 10,
        min_confidence: float = 0.5,
        skip_zones: set[str] | None = None,
    ) -> None:
        self.min_name_length = min_name_length
        self.max_name_length = max_name_length
        self.min_definition_length = min_definition_length
        self.min_confidence = min_confidence
        self.skip_zones = skip_zones or {"footnote", "caption"}

    def validate(self, entities: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Filter entities, returning only those that pass all rules.

        Each entity dict should have at minimum:
        - canonical_name: str
        - definition: str (optional)
        - confidence: float (optional, default 0.5)
        - _zone: str (optional, from document zone metadata)
        """
        valid = []
        for entity in entities:
            if self._is_valid(entity):
                valid.append(entity)
            else:
                logger.debug(
                    "Filtered entity: %s (reason: %s)",
                    entity.get("canonical_name", "?"),
                    self._rejection_reason(entity),
                )

        logger.info("Validated %d/%d entities", len(valid), len(entities))
        return valid

    # Patterns indicating speculative/ghost entities
    GHOST_PATTERNS = [
        "non menzionat",
        "non esplicit",
        "implicitamente",
        "non viene trattato",
        "non compare",
        "non è presente",
        "non appare",
    ]

    # Italian articles/pronouns that indicate a sentence fragment, not a concept name
    _SENTENCE_STARTERS_IT = (
        "i ",
        "il ",
        "la ",
        "le ",
        "gli ",
        "lo ",
        "un ",
        "una ",
        "l'",
        "l\u2019",  # apostrophe variants
    )
    # Verbs/patterns that, if present in a name after an article, signal a sentence fragment
    _SENTENCE_VERBS_IT = (
        " include",
        " comprende",
        " deve ",
        " devono ",
        " sono ",
        " si ",
        " viene ",
        " vengono ",
        " ha ",
        " hanno ",
        " richiede",
        "includono",
        "comprendono",
        "riguardano",
        "prevedono",
        " tipici ",
        " tipica ",
        " tipiche ",  # e.g. "Esempi tipici di..."
    )
    # Prefixes that always indicate a sentence fragment or list intro
    _LIST_INTRO_PREFIXES = (
        "esempi ",
        "esempi di ",
        "esempi tipici",
        "tra i ",
        "tra le ",
        "tra gli ",
        "alcune ",
        "alcuni ",
    )

    # Rule 9: Generic/tautological definition patterns (Italian)
    _GENERIC_DEFINITION_PATTERNS = [
        re.compile(
            r"^(un|una|il|la|l') ?(concetto|aspetto|elemento|parte|componente|fattore|tema|argomento) "
            r"(importante|fondamentale|chiave|essenziale|centrale|rilevante|significativ[oa])",
            re.IGNORECASE,
        ),
        re.compile(r"^si riferisce a ", re.IGNORECASE),
        re.compile(r"^riguarda ", re.IGNORECASE),
    ]

    # Rule 10: Italian verbs that signal a sentence used as an entity name
    _VERBS_IN_NAMES = (
        " essere ",
        " avere ",
        " fare ",
        " dovere ",
        " potere ",
        " utilizzare ",
        " applicare ",
        " garantire ",
        " assicurare ",
        " definire ",
        " rappresentare ",
        " costituire ",
    )

    # Rule 12: Rationale phrases suggesting the entity is incidental/non-teachable
    _WEAK_RATIONALE_PATTERNS = [
        "esempio citato",
        "menzionato di passaggio",
        "accennato",
        "riferimento generico",
        "non definito",
    ]

    def _is_valid(self, entity: dict[str, Any]) -> bool:
        """Check all validation rules."""
        name = entity.get("canonical_name", "")
        definition = entity.get("definition", "")
        confidence = entity.get("confidence", 0.5)
        zone = entity.get("_zone", "")

        # Rule 1: Name length
        if len(name) < self.min_name_length or len(name) > self.max_name_length:
            return False

        # Rule 2: Not all-uppercase if >3 words
        words = name.split()
        if len(words) > 3 and name == name.upper():
            return False

        # Rule 3: Definition length (skip empty/too-short definitions)
        if len(definition.strip()) < self.min_definition_length:
            return False

        # Rule 4: Confidence threshold
        if confidence < self.min_confidence:
            return False

        # Rule 5: Zone filtering
        if zone and zone.lower() in self.skip_zones:
            return False

        # Rule 6: Ghost entity detection (speculative definitions)
        defn_lower = definition.lower()
        for pattern in self.GHOST_PATTERNS:
            if pattern in defn_lower:
                return False

        # Rule 7: Reject sentence fragments used as entity names.
        # e.g. "I DPI nelle aree alimentari includono", "Esempi tipici di CCP..."
        # These are list-introductory sentences extracted by mistake, not concept names.
        name_lower = name.lower().strip()

        # 7a: List-intro prefixes (regardless of article)
        if any(name_lower.startswith(prefix) for prefix in self._LIST_INTRO_PREFIXES):
            return False

        # 7b: Article/pronoun starter + verb or 5+ words
        if any(name_lower.startswith(starter) for starter in self._SENTENCE_STARTERS_IT):
            if any(verb in name_lower for verb in self._SENTENCE_VERBS_IT):
                return False
            if len(words) >= 5:
                return False

        # Rule 8: Reject document-name or generic single-word entities without
        # meaningful content (e.g. "haccp", "documento", filename-like strings).
        # A valid entity name should have either multiple words or clear domain nouns.
        if len(words) == 1 and name_lower == name_lower.lower() and len(name) < 8:
            # Very short, all-lowercase single word — likely a document title or noise
            return False

        # Rule 9: Generic/tautological definition detection.
        # Reject definitions that are generic filler ("un aspetto importante di...")
        # or pure tautologies (definition restates the entity name with <=4 extra words).
        defn_stripped = definition.strip()
        for pattern in self._GENERIC_DEFINITION_PATTERNS:
            if pattern.search(defn_stripped):
                return False

        # Tautology check: definition is just the entity name + a handful of words
        name_words = set(name_lower.split())
        defn_words = defn_stripped.lower().split()
        extra_words = [w for w in defn_words if w not in name_words]
        if len(defn_words) > 0 and len(extra_words) <= 4:
            return False

        # Rule 10: Reject entity names with 6+ words that contain Italian verbs.
        # These are typically full sentences extracted by mistake.
        if len(words) >= 6:
            padded = f" {name_lower} "
            if any(verb in padded for verb in self._VERBS_IN_NAMES):
                return False

        # Rule 12: Rationale-based filtering.
        # If the entity dict carries a rationale field, reject when the rationale
        # contains patterns suggesting the entity is incidental, not teachable.
        rationale = entity.get("rationale", "") or ""
        if rationale:
            rationale_lower = rationale.lower()
            for weak_pattern in self._WEAK_RATIONALE_PATTERNS:
                if weak_pattern in rationale_lower:
                    return False

        return True

    def _rejection_reason(self, entity: dict[str, Any]) -> str:
        """Return human-readable reason for rejection (for logging)."""
        name = entity.get("canonical_name", "")
        definition = entity.get("definition", "")
        confidence = entity.get("confidence", 0.5)
        zone = entity.get("_zone", "")

        if len(name) < self.min_name_length:
            return f"name too short ({len(name)} < {self.min_name_length})"
        if len(name) > self.max_name_length:
            return f"name too long ({len(name)} > {self.max_name_length})"
        words = name.split()
        if len(words) > 3 and name == name.upper():
            return "all-uppercase name with >3 words"
        if len(definition.strip()) < self.min_definition_length:
            return (
                f"definition too short ({len(definition.strip())} < {self.min_definition_length})"
            )
        if confidence < self.min_confidence:
            return f"confidence too low ({confidence} < {self.min_confidence})"
        if zone and zone.lower() in self.skip_zones:
            return f"zone filtered ({zone})"
        defn_lower = definition.lower()
        for pattern in self.GHOST_PATTERNS:
            if pattern in defn_lower:
                return f"ghost entity (definition contains '{pattern}')"

        # Rule 9: Generic/tautological definition
        defn_stripped = definition.strip()
        for pattern in self._GENERIC_DEFINITION_PATTERNS:
            if pattern.search(defn_stripped):
                return f"generic/tautological definition (matches pattern '{pattern.pattern[:40]}')"
        name_lower = name.lower()
        name_words = set(name_lower.split())
        defn_words = defn_stripped.lower().split()
        extra_words = [w for w in defn_words if w not in name_words]
        if len(defn_words) > 0 and len(extra_words) <= 4:
            return f"tautological definition (entity name restated with {len(extra_words)} extra words)"

        # Rule 10: Sentence-like entity name with 6+ words and Italian verbs
        if len(words) >= 6:
            name_lower_padded = f" {name_lower} "
            for verb in self._VERBS_IN_NAMES:
                if verb in name_lower_padded:
                    return f"sentence-like entity name (6+ words containing verb '{verb.strip()}')"

        # Rule 12: Weak rationale
        rationale = entity.get("rationale", "") or ""
        if rationale:
            rationale_lower = rationale.lower()
            for weak_pattern in self._WEAK_RATIONALE_PATTERNS:
                if weak_pattern in rationale_lower:
                    return f"weak rationale (contains '{weak_pattern}')"

        return "unknown"
