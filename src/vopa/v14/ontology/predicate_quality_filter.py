"""Deterministic post-filter for predicate quality enforcement.

Applies evidence-based rejection rules to triples AFTER LLM extraction
and BEFORE SHACL validation. This is layer 2 of the two-layer defense.

Rejection codes:
- PF_NO_EVIDENCE: Missing or empty evidence span
- PF_USES_TOOL_NO_COOC: usesTool without tool co-occurrence in evidence
- PF_USES_TOOL_NO_VERB: usesTool without operative verb in evidence
- PF_USES_TOOL_SUBJECT_TYPE: usesTool with Strumento/Tool subject
- PF_RESP_SUBJECT_TYPE: hasResponsibility with non-Role subject
- PF_RESP_NO_ASSIGN_VERB: hasResponsibility without assignment verb
- PF_GOVERNEDBY_NOT_NORMATIVE: governedBy without normative language
- PF_GOVERNEDBY_NO_GOVERN_VERB: governedBy without governing verb
- PF_GOVERNEDBY_OBJECT_TYPE_STRICT: governedBy object is not a normative artifact type
- PF_GOVERNEDBY_COMPITO_HIGH_BAR: governedBy with compito subject requires higher confidence
- PF_GOVERNEDBY_VERB_NOT_BINDING: govern verb found but entity not within binding distance
- PF_ASSESSEDBY_NO_ASSESS_CUE: assessedBy without assessment cue in evidence
- PF_ASSESSEDBY_NO_ASSESS_VERB: assessedBy without assessment verb
- PF_PERFORMEDBY_NO_ROLE_BINDING: performedBy without role in evidence
- PF_PREREQ_NO_DIRECTION: prerequisiteOf without directional language
- PF_PREREQ_REVERSED: prerequisiteOf with reverse direction detected
- PF_RELATEDTO_NO_COOCCURRENCE: relatedTo without both entity tokens in evidence
- PF_RELATEDTO_NO_DIRECT_LINK: relatedTo without linking keyword or proximity
- PF_RELATEDTO_SPECIFIC_AVAILABLE: relatedTo when a more specific predicate applies
- PF_LOW_CONFIDENCE: confidence below per-predicate threshold
"""

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime

from .constants import OntologyClass, OntologyPredicate
from .dependency_direction import check_prerequisite_direction
from .schema import OntologyTriple

logger = logging.getLogger(__name__)

# Per-predicate confidence thresholds (V2 — stricter for high-FP predicates)
CONFIDENCE_THRESHOLDS = {
    OntologyPredicate.RELATED_TO: 0.82,  # V3 — relaxed from 0.85 for recall recovery
    OntologyPredicate.GOVERNED_BY: 0.85,  # Stricter — high FP rate
    # All others default to 0.80
}
DEFAULT_CONFIDENCE_THRESHOLD = 0.80

# Minimum confidence threshold — kept for backwards compatibility, uses DEFAULT
LOW_CONFIDENCE_THRESHOLD = DEFAULT_CONFIDENCE_THRESHOLD

# Predicates requiring strict filtering (8 in V2 — relatedTo + partOf added)
FILTERED_PREDICATES = {
    OntologyPredicate.USES_TOOL,
    OntologyPredicate.HAS_RESPONSIBILITY,
    OntologyPredicate.GOVERNED_BY,
    OntologyPredicate.ASSESSED_BY,
    OntologyPredicate.PERFORMED_BY,
    OntologyPredicate.PREREQUISITE_OF,
    OntologyPredicate.RELATED_TO,  # NEW — V2
    OntologyPredicate.PART_OF,  # NEW — V2 (inverted containment check)
}

# Assessment cue keywords — object must match one of these types
ASSESSMENT_CUES = [
    "quiz",
    "test",
    "esame",
    "prova",
    "verifica",
    "simulazione",
    "simulazione pratica",
    "esercizio",
    "esercizi pratici",
    "esercizi di previsione",
    "rubrica",
    "rubrica di valutazione",
    "caso studio",
    "caso di studio",
    "case study",
    "role play",
    "role-play",
    "laboratorio",
    "laboratorio pratico",
    "workshop",
    "workshop valutativo",
    "workshop dimostrativo",
    "scenario",
    "valutazione",
    "assessment",
    "examination",
    "sessione di test",
    "progetto pratico",
    "coaching simulato",
]

# Assessment verbs required in evidence text (covers masculine/feminine agreement)
ASSESSMENT_VERBS = [
    # masculine (valutato)
    "è valutato tramite",
    "viene valutato con",
    "viene valutato tramite",
    "verrà valutato",
    "si valuta con",
    "si valuta attraverso",
    # feminine (valutata)
    "è valutata tramite",
    "viene valutata con",
    "viene valutata tramite",
    "verrà valutata",
    "si valuta attraverso",
    # verificato/verificata
    "è verificato da",
    "viene verificato con",
    "viene verificato da",
    "viene verificato",
    "è verificata da",
    "viene verificata con",
    "viene verificata da",
    "viene verificata",
    # misurato/misurata
    "è misurato tramite",
    "viene misurato",
    "è misurata tramite",
    "viene misurata",
    # accertato/accertata
    "viene accertato tramite",
    "viene accertata tramite",
    # esaminato/esaminata
    "è esaminato con",
    "è esaminata con",
    # testato/testata
    "viene testato",
    "viene testata",
    # generic
    "la valutazione avviene",
]

# Normative/regulatory keywords required for governedBy evidence
NORMATIVE_KEYWORDS = [
    "regolamento",
    "normativa",
    "legge",
    "decreto",
    "direttiva",
    "standard",
    "policy",
    "politica",
    "regolato",
    "conforme",
    "conformità",
    "ai sensi",
    "disciplinato",
    "prescritto",
    "obbligatorio",
    "in base a",
    "secondo",
    "norma",
    "è regolato da",
    "è disciplinato da",
    "è prescritto da",
    "è obbligatorio ai sensi di",
    "impone",
    "richiede",
    "prescrive",
    "deve rispettare",
    "in conformità a",
    "nel rispetto di",
    "è soggetto a",
    "è conforme a",
    "in ottemperanza a",
    "a norma di",
    "secondo la normativa",
    "secondo il regolamento",
]

# Governing verbs required in evidence for governedBy
GOVERN_VERBS = [
    "è regolato da",
    "è disciplinato da",
    "è prescritto da",
    "è obbligatorio ai sensi di",
    "impone",
    "richiede",
    "prescrive",
    "deve rispettare",
    "ai sensi del",
    "ai sensi della",
    "ai sensi dei",
    "ai sensi delle",
    "in conformità a",
    "nel rispetto di",
    "è soggetto a",
    "è conforme a",
    "in ottemperanza a",
    "a norma di",
    "secondo la normativa",
    "secondo il regolamento",
]

# Operative verbs required for usesTool evidence
TOOL_USE_VERBS_IT = [
    "usa",
    "usano",
    "utilizza",
    "utilizzano",
    "si avvale di",
    "sfrutta",
    "impiega",
    "impiegano",
    "tramite",
    "mediante",
    "con l'ausilio di",
    "con l'aiuto di",
    "attraverso",
    "per mezzo di",
    "si serve di",
]
TOOL_USE_VERBS_EN = [
    "using",
    "uses",
    "via",
    "through",
    "with the help of",
    "leverages",
    "employs",
]
TOOL_USE_VERBS = TOOL_USE_VERBS_IT + TOOL_USE_VERBS_EN

# Subject type name prefixes that disqualify usesTool (tool cannot use tool)
TOOL_SUBJECT_BLOCKLIST_PREFIXES = [
    "strumento",
    "tool",
]

# Responsibility assignment verbs required in evidence for hasResponsibility
RESPONSIBILITY_ASSIGN_VERBS = [
    "è responsabile di",
    "è responsabile per",
    "ha la responsabilità di",
    "è incaricato di",
    "è tenuto a",
    "gestisce",
    "si occupa di",
    "risponde di",
    "risponde per",
    "ha il compito di",
    "deve svolgere",
    "deve eseguire",
    "deve garantire",
    "è il referente di",
]

# Subject name prefixes that are NOT roles (triggers PF_RESP_SUBJECT_TYPE)
NON_ROLE_SUBJECT_PREFIXES = [
    "processo",
    "procedura",
    "compito",
    "normativa",
    "regolamento",
    "strumento",
    "concetto",
    "dominio",
]

# governedBy: object type filtering (V2 — strict object class check)
GOVERNEDBY_OBJECT_BLOCKLIST = [
    "concetto",
    "concept",
    "framework",
    "dominio",
    "domain",
    "tecnica",
    "technique",
    "metodologia",
    "methodology",
    "skill",
    "competenza",
]
GOVERNEDBY_OBJECT_REQUIRED_TYPES = [
    "normativa",
    "regolamento",
    "legge",
    "decreto",
    "direttiva",
    "standard",
    "policy",
    "politica",
    "sistema",
    "iso",
    "gdpr",
    "hipaa",
    "sox",
    "gaap",
    "haccp",
]

# relatedTo: linking keywords that must appear in evidence (V2)
# Includes masculine (-o) and feminine (-a) Italian agreement forms.
RELATED_TO_LINK_KEYWORDS = [
    # Italian — masculine forms
    "è correlato a",
    "è associato a",
    "è collegato a",
    "è legato a",
    "è connesso a",
    "è complementare a",
    # Italian — feminine forms
    "è correlata a",
    "è associata a",
    "è collegata a",
    "è legata a",
    "è connessa a",
    "è complementare a",
    # Italian — invariant / verb phrases
    "si integra con",
    "è in relazione con",
    "insieme a",
    "in combinazione con",
    "si affianca a",
    # Italian — V3 additions (active/reflexive co-mention patterns)
    "si integrano",
    "si completano",
    "sono complementari",
    "interagiscono con",
    "ha un impatto su",
    "influenza",
    "coesiste con",
    "è strettamente correlato a",
    # English
    "related to",
    "associated with",
    "linked to",
    "connected to",
    "combined with",
    "together with",
]

# relatedTo demotion: (subject_class, object_class) → preferred specific predicate
# If the class pair matches, relatedTo should be demoted to the specific predicate.
SPECIFIC_PREDICATE_MAP: dict[tuple[str, str], str] = {
    ("Procedure", "Skill"): "requiresSkill",
    ("Role", "Skill"): "requiresSkill",
    ("Procedure", "Tool"): "usesTool",
    ("Role", "Tool"): "usesTool",
    ("Procedure", "Policy"): "governedBy",
    ("Concept", "Policy"): "governedBy",
    ("Procedure", "Role"): "performedBy",
    ("Skill", "Procedure"): "assessedBy",
    ("Concept", "Procedure"): "assessedBy",
    ("Procedure", "Metric"): "measuredBy",
    ("Concept", "Metric"): "measuredBy",
    ("Role", "Procedure"): "hasResponsibility",
    ("Role", "Concept"): "hasResponsibility",
}

# partOf: containment verbs that indicate subject CONTAINS object (inverted direction)
# "X includono Y" means Y partOf X, not X partOf Y
CONTAINMENT_VERBS_IT = [
    "includono",
    "include",
    "includere",
    "comprende",
    "comprendono",
    "contiene",
    "contengono",
    "è composto da",
    "è formato da",
    "si compone di",
    "consiste in",
    "consiste di",
]
CONTAINMENT_VERBS_EN = [
    "includes",
    "include",
    "contains",
    "contain",
    "comprises",
    "is composed of",
    "consists of",
]
CONTAINMENT_VERBS = CONTAINMENT_VERBS_IT + CONTAINMENT_VERBS_EN

# Binding verbs required in evidence for performedBy
PERFORMED_BY_BINDING_VERBS_IT = [
    "è eseguito da",
    "viene eseguito da",
    "è svolto da",
    "viene svolto da",
    "è condotto da",
    "viene condotto da",
    "è realizzato da",
    "viene realizzato da",
    "è effettuato da",
    "viene effettuato da",
    "è gestito da",
    "spetta a",
    "è compito di",
    "è a carico di",
    "è di competenza di",
    "è responsabilità di",
    "è affidata a",
    "è delegato a",
]
PERFORMED_BY_BINDING_VERBS_EN = [
    "performed by",
    "carried out by",
    "executed by",
    "conducted by",
    "managed by",
    "done by",
]
PERFORMED_BY_BINDING_VERBS = PERFORMED_BY_BINDING_VERBS_IT + PERFORMED_BY_BINDING_VERBS_EN

# V3: Active-voice Italian verbs for performedBy (covers "il responsabile gestisce...")
PERFORMED_BY_ACTIVE_VERBS_IT = [
    "gestisce",
    "esegue",
    "conduce",
    "coordina",
    "supervisiona",
    "dirige",
    "guida",
    "sovraintende",
    "cura",
    "presiede",
    "compete a",
    "provvede a",
]


@dataclass
class FilterStats:
    """Statistics from a filter run."""

    total_in: int = 0
    total_out: int = 0
    rejected_by_code: dict[str, int] = field(default_factory=dict)


class PredicateQualityFilter:
    """Deterministic post-filter for predicate-level quality enforcement.

    Applies evidence-based hard-rejection rules to the 6 failing predicates
    identified in evaluation/ws5_final_annotation_report.md. Conservative
    default: reject when evidence is ambiguous or insufficient.

    Two-layer defense:
    - Layer 1 (pre-emit): Prompt hardening in ontology_mapping.yaml
    - Layer 2 (post-filter): This class — deterministic rejection after extraction

    Public API:
    - filter(triples) → (accepted, rejected)  [primary]
    - filter_triples(triples) → (accepted, rejected)  [alias for pipeline compat]
    - filter_stats() → dict with total_accepted, total_rejected, by_code
    - last_stats → FilterStats dataclass from most recent run
    """

    def filter(self, triples: list[OntologyTriple]) -> tuple[list[OntologyTriple], list[dict]]:
        """Filter triples based on predicate-specific evidence rules.

        Args:
            triples: List of extracted triples to filter.

        Returns:
            Tuple of (accepted_triples, rejected_records).
            Each rejected record is a dict with: triple (dict), reason_code,
            reason_detail, rejection_timestamp.
            Use filter_stats() to inspect rejection counts after the call.
        """
        accepted, _, rejected_records = self._run_filter(triples)
        return accepted, rejected_records

    def filter_triples(
        self, triples: list[OntologyTriple]
    ) -> tuple[list[OntologyTriple], list[dict]]:
        """Alias for filter() — used by pipeline._stage_ontology_processing."""
        return self.filter(triples)

    def _run_filter(
        self, triples: list[OntologyTriple]
    ) -> tuple[list[OntologyTriple], list[OntologyTriple], list[dict]]:
        """Core filter logic — returns (accepted, rejected_triples, rejected_records)."""
        accepted: list[OntologyTriple] = []
        rejected_triples: list[OntologyTriple] = []
        rejected_records: list[dict] = []
        stats = FilterStats(total_in=len(triples))
        timestamp = datetime.now(UTC).isoformat()

        for triple in triples:
            reason_code, reason_detail = self._check_triple(triple)
            if reason_code:
                rejected_triples.append(triple)
                rejected_records.append(
                    {
                        "triple": triple.to_dict(),
                        "reason_code": reason_code,
                        "reason_detail": reason_detail,
                        "rejection_timestamp": timestamp,
                    }
                )
                stats.rejected_by_code[reason_code] = stats.rejected_by_code.get(reason_code, 0) + 1
                logger.info(
                    f"REJECTED {triple.predicate.value}: "
                    f"{triple.subject} → {triple.object} "
                    f"[{reason_code}] {reason_detail}"
                )
            else:
                accepted.append(triple)

        stats.total_out = len(accepted)
        logger.info(
            f"PredicateQualityFilter: {stats.total_in} in, "
            f"{stats.total_out} out, {len(rejected_triples)} rejected. "
            f"By code: {stats.rejected_by_code}"
        )

        self._last_stats = stats
        return accepted, rejected_triples, rejected_records

    def filter_stats(self) -> dict:
        """Return stats from the most recent filter() call.

        Returns:
            Dict with keys: total_accepted, total_rejected, total_in, by_code.
            Returns empty dict if filter() has not been called yet.
        """
        stats = getattr(self, "_last_stats", None)
        if stats is None:
            return {}
        return {
            "total_accepted": stats.total_out,
            "total_rejected": stats.total_in - stats.total_out,
            "total_in": stats.total_in,
            "by_code": dict(stats.rejected_by_code),
        }

    @property
    def last_stats(self) -> FilterStats | None:
        return getattr(self, "_last_stats", None)

    def _check_triple(self, triple: OntologyTriple) -> tuple[str, str]:
        """Check a single triple against all applicable rules.

        Returns:
            (reason_code, reason_detail) if rejected, ("", "") if accepted.
        """
        pred = triple.predicate

        # Only apply strict filtering to the 6 failing predicates
        if pred not in FILTERED_PREDICATES:
            return "", ""

        # Universal check: per-predicate confidence threshold
        threshold = CONFIDENCE_THRESHOLDS.get(pred, DEFAULT_CONFIDENCE_THRESHOLD)
        if triple.confidence < threshold:
            return (
                "PF_LOW_CONFIDENCE",
                f"confidence={triple.confidence:.2f} < {threshold} for {pred.value}",
            )

        # Extract evidence text (conservative: reject if missing)
        evidence_text = ""
        if triple.evidence_span and triple.evidence_span.text_snippet:
            evidence_text = triple.evidence_span.text_snippet.lower()

        # Predicate-specific checks
        if pred == OntologyPredicate.USES_TOOL:
            return self._check_uses_tool(triple, evidence_text)
        elif pred == OntologyPredicate.HAS_RESPONSIBILITY:
            return self._check_has_responsibility(triple, evidence_text)
        elif pred == OntologyPredicate.GOVERNED_BY:
            return self._check_governed_by(triple, evidence_text)
        elif pred == OntologyPredicate.ASSESSED_BY:
            return self._check_assessed_by(triple, evidence_text)
        elif pred == OntologyPredicate.PERFORMED_BY:
            return self._check_performed_by(triple, evidence_text)
        elif pred == OntologyPredicate.PREREQUISITE_OF:
            return self._check_prerequisite_of(triple, evidence_text)
        elif pred == OntologyPredicate.RELATED_TO:
            return self._check_related_to(triple, evidence_text)
        elif pred == OntologyPredicate.PART_OF:
            return self._check_part_of(triple, evidence_text)

        return "", ""

    # ------------------------------------------------------------------
    # usesTool checks
    # ------------------------------------------------------------------

    def _check_uses_tool(self, triple: OntologyTriple, evidence: str) -> tuple[str, str]:
        """usesTool: tool name must co-occur in evidence + operative verb required.

        Rules applied:
        - PF_USES_TOOL_SUBJECT_TYPE: subject is Strumento/Tool type (tool-uses-tool invalid)
        - PF_USES_TOOL_NO_COOC: tool name not found in evidence text
        - PF_USES_TOOL_NO_VERB: no operative verb connecting subject and tool
        """
        # Check subject type: Strumento/tool subjects cannot use other tools
        subject_lower = triple.subject.lower()
        if any(subject_lower.startswith(prefix) for prefix in TOOL_SUBJECT_BLOCKLIST_PREFIXES):
            return (
                "PF_USES_TOOL_SUBJECT_TYPE",
                f"Subject '{triple.subject}' is a tool type — tool cannot usesTool another tool",
            )
        if triple.subject_class == OntologyClass.TOOL:
            return (
                "PF_USES_TOOL_SUBJECT_TYPE",
                "Subject class is Tool — tool cannot usesTool another tool",
            )

        if not evidence:
            return "PF_USES_TOOL_NO_COOC", "No evidence text — conservative reject"

        # Check tool name co-occurrence (PF_USES_TOOL_NO_COOC)
        tool_name = triple.object.lower().replace("_", " ")
        tool_words = [w for w in tool_name.split() if len(w) > 3]

        tool_found = (tool_name in evidence) or (
            tool_words and any(w in evidence for w in tool_words)
        )
        if not tool_found:
            return (
                "PF_USES_TOOL_NO_COOC",
                f"Tool '{triple.object}' not found in evidence — inferred from domain knowledge",
            )

        # Check operative verb (PF_USES_TOOL_NO_VERB)
        if not any(v in evidence for v in TOOL_USE_VERBS):
            return (
                "PF_USES_TOOL_NO_VERB",
                "No operative verb (usa/utilizza/tramite/...) found in evidence",
            )

        return "", ""

    # ------------------------------------------------------------------
    # hasResponsibility checks
    # ------------------------------------------------------------------

    def _check_has_responsibility(self, triple: OntologyTriple, evidence: str) -> tuple[str, str]:
        """hasResponsibility: subject must be Role class + assignment verb required.

        Rules applied:
        - PF_RESP_SUBJECT_TYPE: subject is not Role/person/team type
        - PF_RESP_NO_ASSIGN_VERB: no explicit responsibility assignment verb
        """
        # Check subject class
        if triple.subject_class != OntologyClass.ROLE:
            return (
                "PF_RESP_SUBJECT_TYPE",
                f"Subject class is {triple.subject_class.value} — must be Role",
            )

        # Also check subject name prefix for non-role types that slip through
        subject_lower = triple.subject.lower()
        if any(subject_lower.startswith(prefix) for prefix in NON_ROLE_SUBJECT_PREFIXES):
            return (
                "PF_RESP_SUBJECT_TYPE",
                f"Subject name prefix '{triple.subject}' indicates non-role entity",
            )

        if not evidence:
            return "PF_RESP_NO_ASSIGN_VERB", "No evidence text — conservative reject"

        # Check explicit assignment verb
        if not any(v in evidence for v in RESPONSIBILITY_ASSIGN_VERBS):
            return (
                "PF_RESP_NO_ASSIGN_VERB",
                "No responsibility assignment verb (è responsabile di/gestisce/...) in evidence",
            )

        return "", ""

    # ------------------------------------------------------------------
    # governedBy checks
    # ------------------------------------------------------------------

    def _check_governed_by(self, triple: OntologyTriple, evidence: str) -> tuple[str, str]:
        """governedBy: evidence must contain normative language + governing verb.

        Rules applied:
        - PF_GOVERNEDBY_NOT_NORMATIVE: object is not a normative artifact (checked via evidence)
        - PF_GOVERNEDBY_NO_GOVERN_VERB: no governing/compliance verb in evidence
        - PF_GOVERNEDBY_OBJECT_TYPE_STRICT: object name contains non-normative type token (V2)
        - PF_GOVERNEDBY_COMPITO_HIGH_BAR: compito subject requires confidence>=0.90 + binding (V2)
        - PF_GOVERNEDBY_VERB_NOT_BINDING: govern verb present but no entity within 80 chars (V2)
        """
        if not evidence:
            return "PF_GOVERNEDBY_NOT_NORMATIVE", "No evidence text — conservative reject"

        # V2: PF_GOVERNEDBY_OBJECT_TYPE_STRICT — reject if object looks non-normative
        object_lower = triple.object.lower().replace("_", " ")
        if any(
            object_lower.startswith(bl) or bl in object_lower for bl in GOVERNEDBY_OBJECT_BLOCKLIST
        ):
            return (
                "PF_GOVERNEDBY_OBJECT_TYPE_STRICT",
                f"Object '{triple.object}' contains non-normative type token — not a governing standard",
            )
        if not any(req in object_lower for req in GOVERNEDBY_OBJECT_REQUIRED_TYPES):
            return (
                "PF_GOVERNEDBY_OBJECT_TYPE_STRICT",
                f"Object '{triple.object}' lacks normative type indicator (normativa/standard/policy/...)",
            )

        # Check for normative/regulatory language in evidence
        if not any(kw in evidence for kw in NORMATIVE_KEYWORDS):
            return (
                "PF_GOVERNEDBY_NOT_NORMATIVE",
                "No normative/regulatory language in evidence",
            )

        # Check for governing verb in evidence
        verb_found = None
        for v in GOVERN_VERBS:
            if v in evidence:
                verb_found = v
                break
        if verb_found is None:
            return (
                "PF_GOVERNEDBY_NO_GOVERN_VERB",
                "No governing verb (è regolato da/è disciplinato da/prescrive/...) in evidence",
            )

        # V2: PF_GOVERNEDBY_VERB_NOT_BINDING — check entity token within 80 chars of verb
        verb_pos = evidence.find(verb_found)
        entity_window = evidence[max(0, verb_pos - 80) : verb_pos + len(verb_found) + 80]
        subject_lower = triple.subject.lower().replace("_", " ")
        subject_tokens = [w for w in subject_lower.split() if len(w) > 3]
        object_tokens = [w for w in object_lower.split() if len(w) > 3]
        all_tokens = subject_tokens + object_tokens
        if all_tokens and not any(t in entity_window for t in all_tokens):
            return (
                "PF_GOVERNEDBY_VERB_NOT_BINDING",
                f"Govern verb '{verb_found}' found but no entity token within 80 chars",
            )

        # V2: PF_GOVERNEDBY_COMPITO_HIGH_BAR — compito subjects need confidence >= 0.90 + both tokens in window
        if triple.subject.lower().startswith("compito"):
            if triple.confidence < 0.90:
                return (
                    "PF_GOVERNEDBY_COMPITO_HIGH_BAR",
                    f"compito subject requires confidence >= 0.90, got {triple.confidence:.2f}",
                )
            # Require both subject and object tokens near the govern verb
            subject_in_window = subject_tokens and any(t in entity_window for t in subject_tokens)
            object_in_window = object_tokens and any(t in entity_window for t in object_tokens)
            if not (subject_in_window and object_in_window):
                return (
                    "PF_GOVERNEDBY_COMPITO_HIGH_BAR",
                    "compito subject requires both subject and object tokens within 100 chars of govern verb",
                )

        return "", ""

    # ------------------------------------------------------------------
    # assessedBy checks
    # ------------------------------------------------------------------

    def _check_assessed_by(self, triple: OntologyTriple, evidence: str) -> tuple[str, str]:
        """assessedBy: evidence must contain assessment cue + assessment verb.

        Rules applied:
        - PF_ASSESSEDBY_NO_ASSESS_CUE: object not an assessment vehicle type
        - PF_ASSESSEDBY_NO_ASSESS_VERB: no explicit assessment verb in evidence
        """
        if not evidence:
            return "PF_ASSESSEDBY_NO_ASSESS_CUE", "No evidence text — conservative reject"

        # Check object matches an assessment vehicle type
        object_lower = triple.object.lower().replace("_", " ")

        cue_found = any(cue in evidence for cue in ASSESSMENT_CUES) or any(
            cue in object_lower for cue in ASSESSMENT_CUES
        )
        if not cue_found:
            return (
                "PF_ASSESSEDBY_NO_ASSESS_CUE",
                f"Object '{triple.object}' is not an assessment vehicle (quiz/simulazione/role play/...)",
            )

        # Check for explicit assessment verb in evidence
        if not any(v in evidence for v in ASSESSMENT_VERBS):
            return (
                "PF_ASSESSEDBY_NO_ASSESS_VERB",
                "No assessment verb (è valutato tramite/viene verificato/...) in evidence",
            )

        return "", ""

    # ------------------------------------------------------------------
    # performedBy checks
    # ------------------------------------------------------------------

    def _check_performed_by(self, triple: OntologyTriple, evidence: str) -> tuple[str, str]:
        """performedBy: role name must co-occur in evidence + binding verb required.

        V3: Added active-voice Italian verb support with proximity window.

        Rules applied:
        - PF_PERFORMEDBY_NO_ROLE_BINDING: role not found in evidence or no binding verb
        """
        if not evidence:
            return "PF_PERFORMEDBY_NO_ROLE_BINDING", "No evidence text — conservative reject"

        # Check role name co-occurrence in evidence
        role_name = triple.object.lower().replace("_", " ")
        role_words = [w for w in role_name.split() if len(w) > 3]

        role_found = (role_name in evidence) or (
            role_words and any(w in evidence for w in role_words)
        )
        if not role_found:
            return (
                "PF_PERFORMEDBY_NO_ROLE_BINDING",
                f"Role '{triple.object}' not found in evidence — inferred from task domain",
            )

        # Check for passive binding verb in evidence (V2 — unchanged)
        has_passive_binding = any(v in evidence for v in PERFORMED_BY_BINDING_VERBS)

        # Check for active-voice binding (V3 — Italian active constructions)
        has_active_binding = False
        if not has_passive_binding:
            role_tokens = [w for w in role_words if len(w) > 3] if role_words else [role_name]
            for verb in PERFORMED_BY_ACTIVE_VERBS_IT:
                if verb in evidence:
                    verb_pos = evidence.find(verb)
                    window = evidence[max(0, verb_pos - 100) : verb_pos + len(verb) + 100]
                    if any(w in window for w in role_tokens):
                        has_active_binding = True
                        break

        if not has_passive_binding and not has_active_binding:
            return (
                "PF_PERFORMEDBY_NO_ROLE_BINDING",
                "No role binding verb (è eseguito da/gestisce/conduce/...) in evidence",
            )

        return "", ""

    # ------------------------------------------------------------------
    # prerequisiteOf checks
    # ------------------------------------------------------------------

    def _check_prerequisite_of(self, triple: OntologyTriple, evidence: str) -> tuple[str, str]:
        """prerequisiteOf: directional dependency language required.

        Delegates to dependency_direction.check_prerequisite_direction for
        keyword detection and direction validation.

        Rules applied:
        - PF_PREREQ_NO_DIRECTION: no temporal/sequential dependency marker
        - PF_PREREQ_REVERSED: reverse direction detected
        """
        is_valid, reason_code = check_prerequisite_direction(triple)
        if not is_valid:
            if reason_code == "PF_PREREQ_REVERSED":
                return (
                    reason_code,
                    "Reverse directional language detected — subject/object may be swapped",
                )
            return (
                reason_code,
                "No directional dependency language in evidence "
                "(è prerequisito di/prima di/propedeutico a/...)",
            )
        return "", ""

    # ------------------------------------------------------------------
    # partOf checks
    # ------------------------------------------------------------------

    def _check_part_of(self, triple: OntologyTriple, evidence: str) -> tuple[str, str]:
        """partOf: reject when evidence shows inverted containment direction.

        If evidence says "SUBJECT includes/contiene OBJECT", then OBJECT partOf SUBJECT
        is correct, but SUBJECT partOf OBJECT is wrong (inverted).

        Rules applied:
        - PF_PARTOF_INVERTED: subject contains object according to evidence verbs
        """
        if not evidence:
            return "", ""

        subject_lower = triple.subject.lower().replace("_", " ")
        # Check if any containment verb appears after the subject token in evidence
        for verb in CONTAINMENT_VERBS:
            if verb in evidence:
                # Check if subject appears before the containment verb
                verb_pos = evidence.find(verb)
                subject_pos = evidence.find(subject_lower)
                # Also try significant words from subject
                if subject_pos < 0:
                    subject_words = [w for w in subject_lower.split() if len(w) > 2]
                    for sw in subject_words:
                        sp = evidence.find(sw)
                        if sp >= 0 and sp < verb_pos:
                            subject_pos = sp
                            break

                if subject_pos >= 0 and subject_pos < verb_pos:
                    return (
                        "PF_PARTOF_INVERTED",
                        f"Evidence shows '{triple.subject}' contains '{triple.object}' "
                        f"(verb: '{verb}') — direction is inverted",
                    )

        return "", ""

    # ------------------------------------------------------------------
    # relatedTo checks
    # ------------------------------------------------------------------

    def _check_related_to(self, triple: OntologyTriple, evidence: str) -> tuple[str, str]:
        """relatedTo: last-resort predicate — both entities must co-occur + direct link required.

        relatedTo is the predicate of last resort. It should only be emitted when
        no more specific predicate applies. Checks applied in order:

        - PF_RELATEDTO_NO_COOCCURRENCE: subject or object token not found in evidence
        - PF_RELATEDTO_NO_DIRECT_LINK: no linking keyword AND entities not within 150 chars
        - PF_RELATEDTO_SPECIFIC_AVAILABLE: a more specific predicate applies (confidence adjusted)
        """
        if not evidence:
            return "PF_RELATEDTO_NO_COOCCURRENCE", "No evidence text — conservative reject"

        # PF_RELATEDTO_NO_COOCCURRENCE: both entity tokens (>3 chars) must appear in evidence
        subject_lower = triple.subject.lower().replace("_", " ")
        subject_words = [w for w in subject_lower.split() if len(w) > 3]
        subject_found = (subject_lower in evidence) or (
            subject_words and any(w in evidence for w in subject_words)
        )

        object_lower = triple.object.lower().replace("_", " ")
        object_words = [w for w in object_lower.split() if len(w) > 3]
        object_found = (object_lower in evidence) or (
            object_words and any(w in evidence for w in object_words)
        )

        if not subject_found or not object_found:
            missing = []
            if not subject_found:
                missing.append(f"subject '{triple.subject}'")
            if not object_found:
                missing.append(f"object '{triple.object}'")
            return (
                "PF_RELATEDTO_NO_COOCCURRENCE",
                f"Entity token(s) not found in evidence: {', '.join(missing)}",
            )

        # PF_RELATEDTO_NO_DIRECT_LINK: require linking keyword OR entity proximity (<= 150 chars)
        has_link_keyword = any(kw in evidence for kw in RELATED_TO_LINK_KEYWORDS)

        has_proximity = False
        if subject_words and object_words:
            subj_positions = [evidence.find(w) for w in subject_words if evidence.find(w) >= 0]
            obj_positions = [evidence.find(w) for w in object_words if evidence.find(w) >= 0]
            if subj_positions and obj_positions:
                min_dist = min(abs(sp - op) for sp in subj_positions for op in obj_positions)
                has_proximity = min_dist <= 200

        if not has_link_keyword and not has_proximity:
            return (
                "PF_RELATEDTO_NO_DIRECT_LINK",
                "No linking keyword and entity tokens not within 200 chars of each other",
            )

        # Demotion check: reject if more specific predicate applies + adjusted confidence < threshold
        return self._check_relatedto_demotion(triple)

    def _check_relatedto_demotion(self, triple: OntologyTriple) -> tuple[str, str]:
        """Check if relatedTo should be demoted to a more specific predicate.

        relatedTo is the predicate of last resort. If the subject/object class
        combination matches a specific predicate's domain/range, this is a WARNING
        — confidence is lowered by 0.1 and rejected only if resulting value < threshold.

        Returns:
            (PF_RELATEDTO_SPECIFIC_AVAILABLE, detail) if a specific predicate applies and
            adjusted confidence falls below threshold.
            ("", "") if relatedTo is appropriate.
        """
        if triple.subject_class is None or triple.object_class is None:
            return "", ""

        subject_class = triple.subject_class.value  # e.g. "Procedure"
        object_class = triple.object_class.value  # e.g. "Skill"
        key = (subject_class, object_class)

        preferred = SPECIFIC_PREDICATE_MAP.get(key)
        if preferred:
            adjusted = triple.confidence - 0.1
            threshold = CONFIDENCE_THRESHOLDS.get(
                OntologyPredicate.RELATED_TO, DEFAULT_CONFIDENCE_THRESHOLD
            )
            if adjusted < threshold:
                return (
                    "PF_RELATEDTO_SPECIFIC_AVAILABLE",
                    f"relatedTo({subject_class} → {object_class}) should use '{preferred}' instead; "
                    f"adjusted confidence {adjusted:.2f} < threshold {threshold}",
                )

        return "", ""
