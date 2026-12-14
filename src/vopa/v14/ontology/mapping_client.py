"""Schema-locked LLM client for ontology mapping with retry/reject protocol.

This module implements the WS5 Phase 1 mapping pipeline:
1. LLM generates JSON output for chunk → triples
2. Parse retry (max 2 attempts on JSON decode failure)
3. Schema validation retry (max 2 attempts on schema violation)
4. Reject protocol on final failure → human queue

Key guarantees:
- NO non-JSON output enters SHACL validation
- ALL output passes schema validation before proceeding
- Retry/reject metrics are tracked

Production hardening (WS5 Wave 1 A4):
- Enhanced error messages with actionable guidance
- Exponential retry backoff (100ms base)
- Structured rejection logging with full context
- Robust JSON extraction (handles multiple formats)
"""

import json
import logging
import re
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any

from ..llm.protocol import LLMProviderProtocol
from ..prompts import PromptManager
from .constants import OntologyClass, OntologyPredicate
from .predicate_quality_filter import SPECIFIC_PREDICATE_MAP
from .schema import OntologyTriple, SchemaValidationResult, SchemaValidator, parse_triples

logger = logging.getLogger(__name__)

# Retry limits per master plan
MAX_PARSE_RETRIES = 2
MAX_SCHEMA_RETRIES = 2

# Retry backoff (exponential: 100ms, 200ms)
RETRY_BACKOFF_BASE_MS = 100

# V3: Only demote relatedTo at high confidence — let filter handle borderline cases
HIGH_CONFIDENCE_DEMOTION_THRESHOLD = 0.90
MAX_TRIPLES_PER_CHUNK = 64


_PREDICATE_ALIAS_MAP = {
    # Exact aliases seen in production
    "relatesto": "relatedTo",
    "related": "relatedTo",
    "requiredby": "prerequisiteOf",
    "achievedby": "assessedBy",
    # Common style variants
    "has_domain": "hasDomain",
    "requires_skill": "requiresSkill",
    "assessed_by": "assessedBy",
    "at_level": "atLevel",
    "ispartof": "partOf",
    "partof": "partOf",
    "prerequisite": "prerequisiteOf",
    "uses_tool": "usesTool",
    "usestool": "usesTool",
    "governed_by": "governedBy",
    "measured_by": "measuredBy",
    "related_to": "relatedTo",
    "performed_by": "performedBy",
    "has_responsibility": "hasResponsibility",
}


_CLASS_ALIAS_MAP = {
    # Canonical names (case-insensitive)
    "concept": "Concept",
    "procedure": "Procedure",
    "term": "Term",
    "role": "Role",
    "tool": "Tool",
    "policy": "Policy",
    "metric": "Metric",
    "reference": "Reference",
    "skill": "Skill",
    # Legacy / alternate ontologies
    "domain": "Concept",
    "competency": "Skill",
    "learningobjective": "Concept",
    "contentunit": "Reference",
    "assessmentitem": "Reference",
    "proficiencylevel": "Concept",
    "aitool": "Tool",
    "task": "Procedure",
    "student": "Role",
    "persona": "Role",
    "regulation": "Policy",
    "directive": "Policy",
    "standard": "Policy",
}


class MappingResult(str, Enum):
    """Result of ontology mapping attempt."""

    SUCCESS = "success"
    PARSE_FAIL = "parse_fail"  # Failed to parse JSON after retries
    SCHEMA_FAIL = "schema_fail"  # Failed schema validation after retries
    LLM_ERROR = "llm_error"  # LLM API error


@dataclass
class MappingMetrics:
    """Metrics for a mapping operation."""

    parse_attempts: int
    schema_validation_attempts: int
    final_result: MappingResult
    error_messages: list[str]
    rejection_context: dict[str, Any] | None = None  # Full context on rejection


@dataclass
class MappingOutput:
    """Output of a successful mapping operation."""

    triples: list[OntologyTriple]
    metrics: MappingMetrics


class OntologyMappingClient:
    """Schema-locked LLM client for ontology mapping.

    Enforces strict JSON schema compliance with retry/reject protocol.
    """

    def __init__(
        self,
        llm: LLMProviderProtocol,
        prompt_manager: PromptManager,
        max_parse_retries: int = MAX_PARSE_RETRIES,
        max_schema_retries: int = MAX_SCHEMA_RETRIES,
    ) -> None:
        """Initialize mapping client.

        Args:
            llm: LLM provider for text generation.
            prompt_manager: Prompt manager for ontology_mapping.yaml.
            max_parse_retries: Maximum parse retry attempts (default 2).
            max_schema_retries: Maximum schema validation retry attempts (default 2).
        """
        self.llm = llm
        self.prompt_manager = prompt_manager
        self.max_parse_retries = max_parse_retries
        self.max_schema_retries = max_schema_retries
        self.schema_validator = SchemaValidator()

    def map_chunk_to_triples(
        self,
        chunk_id: str,
        chunk_text: str,
        context: dict[str, Any] | None = None,
    ) -> MappingOutput | None:
        """Map a text chunk to ontology triples with retry/reject protocol.

        Args:
            chunk_id: Unique identifier for the chunk.
            chunk_text: Text content to map.
            context: Optional context (entities, relations, etc).

        Returns:
            MappingOutput with triples and metrics on success, None on reject.
        """
        metrics = MappingMetrics(
            parse_attempts=0,
            schema_validation_attempts=0,
            final_result=MappingResult.LLM_ERROR,
            error_messages=[],
        )

        # Phase 1: Parse retry loop (max 2 attempts)
        parsed_data: dict[str, Any] | None = None

        for attempt in range(1, self.max_parse_retries + 1):
            metrics.parse_attempts = attempt
            logger.debug(f"Parse attempt {attempt}/{self.max_parse_retries} for chunk {chunk_id}")
            raw_response = ""

            try:
                raw_response = self._call_llm(chunk_id, chunk_text, context, attempt)
                parsed_data = self._parse_json(raw_response)
                parsed_data = self._normalize_mapping_payload(
                    parsed_data=parsed_data,
                    chunk_id=chunk_id,
                    chunk_text=chunk_text,
                )
                logger.debug(f"Parse attempt {attempt} succeeded for chunk {chunk_id}")
                break  # Success

            except (json.JSONDecodeError, ValueError) as e:
                error_msg = self._format_parse_error(e, raw_response, attempt)
                logger.warning(error_msg)
                metrics.error_messages.append(error_msg)

                if attempt >= self.max_parse_retries:
                    metrics.final_result = MappingResult.PARSE_FAIL
                    metrics.rejection_context = {
                        "chunk_id": chunk_id,
                        "chunk_text_preview": chunk_text[:200] + "..."
                        if len(chunk_text) > 200
                        else chunk_text,
                        "last_raw_response": raw_response[:500] + "..."
                        if len(raw_response) > 500
                        else raw_response,
                        "parse_attempts": attempt,
                        "error_type": "json_decode_failure",
                    }
                    logger.error(
                        f"Parse REJECTED for chunk {chunk_id} after {attempt} attempts. "
                        f"Context: {metrics.rejection_context}"
                    )
                    return None

                # Exponential backoff before retry
                self._backoff_sleep(attempt)

            except Exception as e:
                # LLM API error or other unexpected error
                error_msg = f"LLM error on attempt {attempt}: {type(e).__name__}: {e}"
                logger.error(error_msg)
                metrics.error_messages.append(error_msg)
                metrics.final_result = MappingResult.LLM_ERROR
                metrics.rejection_context = {
                    "chunk_id": chunk_id,
                    "error_type": "llm_api_error",
                    "exception": str(e),
                }
                return None

        # Phase 2: Schema validation retry loop (max 2 attempts)
        if parsed_data is None:
            metrics.final_result = MappingResult.PARSE_FAIL
            return None

        for attempt in range(1, self.max_schema_retries + 1):
            metrics.schema_validation_attempts = attempt
            logger.debug(
                f"Schema validation attempt {attempt}/{self.max_schema_retries} for chunk {chunk_id}"
            )

            result, errors = self.schema_validator.validate(parsed_data)

            if result == SchemaValidationResult.PASS:
                # SUCCESS - parse triples, apply relatedTo demotion, and return
                triples = parse_triples(parsed_data)
                triples, demoted = self._demote_relatedto_triples(triples, chunk_id)
                metrics.final_result = MappingResult.SUCCESS
                logger.info(
                    f"Mapping succeeded for chunk {chunk_id}: {len(triples)} triples "
                    f"({len(demoted)} relatedTo demoted) "
                    f"(parse_attempts={metrics.parse_attempts}, "
                    f"schema_attempts={metrics.schema_validation_attempts})"
                )
                return MappingOutput(triples=triples, metrics=metrics)

            # Schema validation failed
            error_summary = self._format_schema_errors(errors, parsed_data)
            error_msg = f"Schema validation attempt {attempt} failed: {error_summary}"
            logger.warning(error_msg)
            metrics.error_messages.append(error_msg)

            if attempt >= self.max_schema_retries:
                metrics.final_result = MappingResult.SCHEMA_FAIL
                metrics.rejection_context = {
                    "chunk_id": chunk_id,
                    "chunk_text_preview": chunk_text[:200] + "..."
                    if len(chunk_text) > 200
                    else chunk_text,
                    "parsed_data_sample": str(parsed_data)[:500] + "..."
                    if len(str(parsed_data)) > 500
                    else str(parsed_data),
                    "validation_errors": errors,
                    "schema_attempts": attempt,
                    "error_type": "schema_validation_failure",
                }
                logger.error(
                    f"Schema validation REJECTED for chunk {chunk_id} after {attempt} attempts. "
                    f"Errors: {error_summary}. Context: {metrics.rejection_context}"
                )
                return None

            # Exponential backoff before retry
            self._backoff_sleep(attempt)

            # Retry with feedback (re-call LLM with error context)
            try:
                retry_context = (context or {}).copy()
                retry_context["validation_errors"] = errors
                raw_response = self._call_llm(
                    chunk_id, chunk_text, retry_context, attempt, is_retry=True
                )
                parsed_data = self._parse_json(raw_response)
                parsed_data = self._normalize_mapping_payload(
                    parsed_data=parsed_data,
                    chunk_id=chunk_id,
                    chunk_text=chunk_text,
                )
            except Exception as e:
                error_msg = f"Retry attempt {attempt} failed: {type(e).__name__}: {e}"
                logger.error(error_msg)
                metrics.error_messages.append(error_msg)
                metrics.final_result = MappingResult.SCHEMA_FAIL
                metrics.rejection_context = {
                    "chunk_id": chunk_id,
                    "error_type": "retry_failure",
                    "exception": str(e),
                }
                return None

        # Should not reach here, but handle gracefully
        metrics.final_result = MappingResult.SCHEMA_FAIL
        return None

    def _call_llm(
        self,
        chunk_id: str,
        chunk_text: str,
        context: dict[str, Any] | None,
        attempt: int,
        is_retry: bool = False,
    ) -> str:
        """Call LLM with mapping prompt.

        Args:
            chunk_id: Chunk identifier.
            chunk_text: Chunk text.
            context: Optional context dict.
            attempt: Current attempt number.
            is_retry: Whether this is a retry after validation failure.

        Returns:
            Raw LLM response text.

        Raises:
            Exception: On LLM API error.
        """
        # Select prompt based on retry status
        if is_retry and context and "validation_errors" in context:
            system_prompt = self.prompt_manager.render(
                "ontology_mapping",
                "system_retry",
                validation_errors=context["validation_errors"],
            )
        else:
            system_prompt = self.prompt_manager.get("ontology_mapping", "system")

        # Build user prompt
        user_vars = {
            "chunk_id": chunk_id,
            "chunk_text": chunk_text,
            "attempt": attempt,
        }

        # Add context if available
        if context:
            if "entities" in context:
                user_vars["entities"] = context["entities"]
            if "relations" in context:
                user_vars["relations"] = context["relations"]

        user_prompt = self.prompt_manager.render("ontology_mapping", "user", **user_vars)

        # Call LLM
        response = self.llm.generate(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            max_tokens=4096,
            temperature=0.1,  # Low temperature for structured output
        )

        return response

    @staticmethod
    def _parse_json(text: str) -> dict[str, Any]:
        """Parse JSON from LLM response, handling multiple formats robustly.

        Args:
            text: Raw LLM response.

        Returns:
            Parsed JSON dict.

        Raises:
            json.JSONDecodeError: If parsing fails after all extraction attempts.
        """
        text = OntologyMappingClient._sanitize_response_text(text)
        candidates = OntologyMappingClient._json_parse_candidates(text)
        result = None
        last_error: json.JSONDecodeError | None = None

        for candidate in candidates:
            try:
                result = json.loads(candidate)
                break
            except json.JSONDecodeError as e:
                last_error = e
                continue

        if result is None:
            preview = text[:120] + "..." if len(text) > 120 else text
            if last_error is not None:
                raise json.JSONDecodeError(
                    f"{last_error.msg}. Failed to parse JSON from response. Preview: {preview}",
                    last_error.doc,
                    last_error.pos,
                )
            raise json.JSONDecodeError(
                f"Failed to parse JSON from response. Preview: {preview}",
                text,
                0,
            )

        # Normalize result to dict
        if not isinstance(result, dict):
            # If it's a list, wrap it
            if isinstance(result, list):
                return {"triples": result}
            raise ValueError(
                f"Expected dict or list from JSON response, got {type(result).__name__}. "
                f"Value: {str(result)[:100]}"
            )

        # Ensure "triples" key exists
        if "triples" not in result:
            # If result looks like a single triple, wrap it
            if "subject" in result and "predicate" in result and "object" in result:
                return {"triples": [result]}
            # Alternate key seen in some models
            if "relations" in result and isinstance(result["relations"], list):
                return {"triples": result["relations"]}

            # Otherwise, error
            raise ValueError(
                f"Expected 'triples' key in JSON response. Got keys: {list(result.keys())}"
            )

        return result

    @staticmethod
    def _backoff_sleep(attempt: int) -> None:
        """Sleep with exponential backoff before retry.

        Args:
            attempt: Current attempt number (1-indexed).
        """
        delay_ms = RETRY_BACKOFF_BASE_MS * (2 ** (attempt - 1))
        time.sleep(delay_ms / 1000.0)

    @staticmethod
    def _format_parse_error(error: Exception, raw_response: str, attempt: int) -> str:
        """Format parse error with actionable guidance.

        Args:
            error: JSONDecodeError from parsing attempt.
            raw_response: The raw LLM response that failed to parse.
            attempt: Current attempt number.

        Returns:
            Formatted error message with guidance.
        """
        preview = raw_response[:150] + "..." if len(raw_response) > 150 else raw_response

        return (
            f"Parse attempt {attempt} failed: {error}. "
            f"Expected valid JSON with 'triples' array. "
            f"Response preview: {preview!r}"
        )

    @staticmethod
    def _sanitize_response_text(text: str) -> str:
        """Sanitize raw LLM response before parsing."""
        if not isinstance(text, str):
            text = str(text)
        # Remove BOM and control chars except \n \r \t
        text = text.replace("\ufeff", "")
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
        return text.strip()

    @staticmethod
    def _json_parse_candidates(text: str) -> list[str]:
        """Generate parse candidates from noisy LLM text."""
        candidates: list[str] = []

        stripped = text.strip()
        if stripped:
            candidates.append(stripped)

        # JSON fenced block
        fenced = re.search(r"```(?:json)?\s*\n?(.*?)\n?\s*```", text, re.DOTALL | re.IGNORECASE)
        if fenced:
            candidate = fenced.group(1).strip()
            if candidate:
                candidates.append(candidate)

        # First balanced object and array
        obj = OntologyMappingClient._extract_balanced_json_fragment(text, "{", "}")
        if obj:
            candidates.append(obj)

        arr = OntologyMappingClient._extract_balanced_json_fragment(text, "[", "]")
        if arr:
            candidates.append(arr)

        # De-duplicate preserving order
        seen: set[str] = set()
        unique: list[str] = []
        for c in candidates:
            if c not in seen:
                seen.add(c)
                unique.append(c)
        return unique

    @staticmethod
    def _extract_balanced_json_fragment(text: str, opener: str, closer: str) -> str | None:
        """Extract first balanced JSON fragment from text."""
        start = text.find(opener)
        if start < 0:
            return None

        depth = 0
        in_string = False
        escaped = False
        for idx in range(start, len(text)):
            ch = text[idx]

            if in_string:
                if escaped:
                    escaped = False
                    continue
                if ch == "\\":
                    escaped = True
                    continue
                if ch == '"':
                    in_string = False
                continue

            if ch == '"':
                in_string = True
                continue
            if ch == opener:
                depth += 1
                continue
            if ch == closer:
                depth -= 1
                if depth == 0:
                    return text[start : idx + 1].strip()
        return None

    @staticmethod
    def _normalize_mapping_payload(
        parsed_data: dict[str, Any],
        chunk_id: str,
        chunk_text: str,
    ) -> dict[str, Any]:
        """Normalize model output to maximize schema pass rate on noisy text."""
        raw_triples = parsed_data.get("triples")
        if raw_triples is None and isinstance(parsed_data.get("relations"), list):
            raw_triples = parsed_data.get("relations")
        if isinstance(raw_triples, dict):
            raw_triples = [raw_triples]
        if not isinstance(raw_triples, list):
            return {"triples": []}

        normalized: list[dict[str, Any]] = []
        dropped = 0
        for item in raw_triples:
            triple = OntologyMappingClient._normalize_single_triple(item, chunk_id, chunk_text)
            if triple is None:
                dropped += 1
                continue
            normalized.append(triple)
            if len(normalized) >= MAX_TRIPLES_PER_CHUNK:
                break

        if dropped > 0:
            logger.info(
                "Dropped %d invalid ontology triples during normalization (chunk=%s)",
                dropped,
                chunk_id,
            )

        return {"triples": normalized}

    @staticmethod
    def _normalize_single_triple(
        item: Any,
        chunk_id: str,
        chunk_text: str,
    ) -> dict[str, Any] | None:
        """Normalize a single triple shape into schema-compliant structure."""
        if not isinstance(item, dict):
            return None

        subject_raw = item.get("subject")
        object_raw = item.get("object")
        subject = OntologyMappingClient._extract_entity_label(subject_raw)
        obj = OntologyMappingClient._extract_entity_label(object_raw)
        if not subject or not obj:
            return None

        subject_class_raw = item.get("subject_class")
        if not subject_class_raw and isinstance(subject_raw, dict):
            subject_class_raw = subject_raw.get("class") or subject_raw.get("type")

        object_class_raw = item.get("object_class")
        if not object_class_raw and isinstance(object_raw, dict):
            object_class_raw = object_raw.get("class") or object_raw.get("type")

        predicate = OntologyMappingClient._canonicalize_predicate(item.get("predicate"))
        if not predicate:
            return None

        subject_class = OntologyMappingClient._canonicalize_class(subject_class_raw)
        if subject_class is None:
            if subject_class_raw is None or not str(subject_class_raw).strip():
                subject_class = OntologyMappingClient._guess_class(subject)
            else:
                # Keep explicit unknown class as-is to trigger schema retry/fail path.
                subject_class = str(subject_class_raw).strip()

        object_class = OntologyMappingClient._canonicalize_class(object_class_raw)
        if object_class is None:
            if object_class_raw is None or not str(object_class_raw).strip():
                object_class = OntologyMappingClient._guess_class(obj)
            else:
                object_class = str(object_class_raw).strip()

        confidence = OntologyMappingClient._normalize_confidence(item.get("confidence"))
        evidence = OntologyMappingClient._normalize_evidence_span(
            item.get("evidence_span"),
            chunk_id=chunk_id,
            chunk_text=chunk_text,
            subject=subject,
            predicate=predicate,
            obj=obj,
        )

        return {
            "subject": subject.strip(),
            "subject_class": subject_class,
            "predicate": predicate,
            "object": obj.strip(),
            "object_class": object_class,
            "confidence": confidence,
            "evidence_span": evidence,
        }

    @staticmethod
    def _extract_entity_label(entity: Any) -> str:
        if isinstance(entity, str):
            return entity
        if isinstance(entity, dict):
            for key in ("label", "name", "id", "value"):
                value = entity.get(key)
                if isinstance(value, str) and value.strip():
                    return value
        return ""

    @staticmethod
    def _canonicalize_predicate(raw: Any) -> str | None:
        if not raw:
            return None
        value = str(raw).strip()
        allowed = {p.value for p in OntologyPredicate}
        if value in allowed:
            return value

        key = re.sub(r"[^a-z0-9_]", "", value.lower())
        if key in _PREDICATE_ALIAS_MAP:
            return _PREDICATE_ALIAS_MAP[key]

        # allow kebab/camel variants, e.g. "related_to", "related-to"
        key = key.replace("-", "_")
        if key in _PREDICATE_ALIAS_MAP:
            return _PREDICATE_ALIAS_MAP[key]
        return None

    @staticmethod
    def _canonicalize_class(raw: Any) -> str | None:
        if not raw:
            return None
        value = str(raw).strip()
        allowed = {c.value for c in OntologyClass}
        if value in allowed:
            return value
        key = re.sub(r"[^a-z0-9]", "", value.lower())
        return _CLASS_ALIAS_MAP.get(key)

    @staticmethod
    def _guess_class(label: str) -> str:
        text = label.lower()
        if any(k in text for k in ("policy", "norma", "regola", "standard", "gdpr")):
            return OntologyClass.POLICY.value
        if any(k in text for k in ("kpi", "metrica", "metric", "indicatore")):
            return OntologyClass.METRIC.value
        if any(k in text for k in ("chatgpt", "copilot", "tool", "software", "sistema")):
            return OntologyClass.TOOL.value
        if any(k in text for k in ("ruolo", "manager", "operatore", "studente", "docente")):
            return OntologyClass.ROLE.value
        if any(k in text for k in ("skill", "abilità", "competenz")):
            return OntologyClass.SKILL.value
        if any(k in text for k in ("procedura", "processo", "task", "attività", "workflow")):
            return OntologyClass.PROCEDURE.value
        if any(k in text for k in ("termine", "glossario", "definizione")):
            return OntologyClass.TERM.value
        return OntologyClass.CONCEPT.value

    @staticmethod
    def _normalize_confidence(raw: Any) -> float:
        if raw is None:
            return 0.7
        try:
            value = float(str(raw).replace(",", ".").strip())
        except (TypeError, ValueError):
            return 0.7
        if value > 1.0 and value <= 100.0:
            value = value / 100.0
        if value < 0.0:
            return 0.0
        if value > 1.0:
            return 1.0
        return value

    @staticmethod
    def _normalize_evidence_span(
        raw: Any,
        chunk_id: str,
        chunk_text: str,
        subject: str,
        predicate: str,
        obj: str,
    ) -> dict[str, Any]:
        snippet = ""
        start = 0
        end = 0

        if isinstance(raw, str):
            snippet = raw.strip()
        elif isinstance(raw, dict):
            snippet = str(raw.get("text_snippet", "")).strip()
            try:
                start = int(raw.get("start_offset", 0))
            except (TypeError, ValueError):
                start = 0
            try:
                end = int(raw.get("end_offset", 0))
            except (TypeError, ValueError):
                end = 0

        if not snippet:
            # Use a short textual anchor as deterministic fallback.
            fallback = chunk_text.strip().replace("\n", " ")
            if fallback:
                snippet = fallback[:220]
            else:
                snippet = f"{subject} {predicate} {obj}"

        if end <= start:
            start = max(0, start)
            end = start + max(1, len(snippet))

        return {
            "chunk_id": chunk_id,
            "start_offset": start,
            "end_offset": end,
            "text_snippet": snippet,
        }

    @staticmethod
    def _demote_relatedto_triples(
        triples: list[OntologyTriple], chunk_id: str
    ) -> tuple[list[OntologyTriple], list[dict]]:
        """Post-extraction relatedTo demotion: reject triples where a specific predicate applies.

        relatedTo is the predicate of last resort. After LLM extraction, any relatedTo
        triple whose (subject_class, object_class) pair maps to a specific predicate in
        SPECIFIC_PREDICATE_MAP is rejected here with a log entry.

        This is a deterministic post-extraction check that runs BEFORE PredicateQualityFilter,
        providing an early-rejection layer closer to the extraction point.

        Args:
            triples: Extracted triples from LLM output.
            chunk_id: Chunk identifier for logging.

        Returns:
            Tuple of (kept_triples, demoted_records).
            Each demoted record has: subject, predicate, object, preferred_predicate, reason.
        """
        kept: list[OntologyTriple] = []
        demoted: list[dict] = []

        for triple in triples:
            if triple.predicate != OntologyPredicate.RELATED_TO:
                kept.append(triple)
                continue

            subject_class = triple.subject_class.value if triple.subject_class else ""
            object_class = triple.object_class.value if triple.object_class else ""
            key = (subject_class, object_class)
            preferred = SPECIFIC_PREDICATE_MAP.get(key)

            if preferred and triple.confidence >= HIGH_CONFIDENCE_DEMOTION_THRESHOLD:
                record = {
                    "chunk_id": chunk_id,
                    "subject": triple.subject,
                    "predicate": "relatedTo",
                    "object": triple.object,
                    "subject_class": subject_class,
                    "object_class": object_class,
                    "preferred_predicate": preferred,
                    "confidence": triple.confidence,
                    "reason": (
                        f"relatedTo({subject_class} → {object_class}) demoted: "
                        f"use '{preferred}' instead (conf={triple.confidence:.2f} >= {HIGH_CONFIDENCE_DEMOTION_THRESHOLD})"
                    ),
                }
                demoted.append(record)
                logger.info(
                    f"DEMOTED relatedTo: {triple.subject} → {triple.object} "
                    f"[{subject_class} → {object_class}] should use '{preferred}' "
                    f"(conf={triple.confidence:.2f}, chunk={chunk_id})"
                )
            elif preferred:
                logger.info(
                    f"Keeping relatedTo (conf={triple.confidence:.2f} < {HIGH_CONFIDENCE_DEMOTION_THRESHOLD}) "
                    f"for filter: {triple.subject} → {triple.object} "
                    f"[{subject_class} → {object_class}] (chunk={chunk_id})"
                )
                kept.append(triple)
            else:
                kept.append(triple)

        return kept, demoted

    @staticmethod
    def _format_schema_errors(errors: list[str], parsed_data: dict[str, Any]) -> str:
        """Format schema validation errors with actionable guidance.

        Args:
            errors: List of validation error messages.
            parsed_data: The parsed data that failed validation.

        Returns:
            Formatted error summary with guidance.
        """
        if not errors:
            return "No errors (unexpected)"

        # Extract common error patterns and provide guidance
        error_types = []

        for error in errors:
            if "enum" in error.lower():
                error_types.append("invalid_enum")
            elif "required" in error.lower():
                error_types.append("missing_field")
            elif "offset" in error.lower():
                error_types.append("invalid_offset")
            elif "confidence" in error.lower():
                error_types.append("invalid_confidence")
            else:
                error_types.append("other")

        unique_types = set(error_types)

        guidance = []
        if "invalid_enum" in unique_types:
            guidance.append("Use only valid OntologyClass and OntologyPredicate enum values")
        if "missing_field" in unique_types:
            guidance.append(
                "Ensure all required fields are present (subject, predicate, object, classes, confidence, evidence_span)"
            )
        if "invalid_offset" in unique_types:
            guidance.append("Ensure end_offset > start_offset in evidence_span")
        if "invalid_confidence" in unique_types:
            guidance.append("Ensure confidence is in range [0.0, 1.0]")

        error_summary = "; ".join(errors[:3])  # Show first 3 errors
        if len(errors) > 3:
            error_summary += f" (and {len(errors) - 3} more)"

        if guidance:
            guidance_str = " | Guidance: " + "; ".join(guidance)
        else:
            guidance_str = ""

        return f"{error_summary}{guidance_str}"
