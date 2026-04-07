"""Two-stage predicate verifier.

Stage 1: PredicateQualityFilter (deterministic, already exists)
Stage 2: This module — LLM verification for borderline confidence triples.

Only verifies triples where:
- confidence is between VERIFY_MIN_CONFIDENCE and VERIFY_MAX_CONFIDENCE
- predicate is in VERIFIED_PREDICATES set
"""
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Optional

from .constants import OntologyPredicate
from .schema import OntologyTriple

logger = logging.getLogger(__name__)

# Borderline confidence range for LLM verification
VERIFY_MIN_CONFIDENCE = 0.80  # Below this, already rejected by filter
VERIFY_MAX_CONFIDENCE = 0.90  # Above this, high enough confidence — skip verification

# Only these predicates get LLM re-verification in the borderline range
VERIFIED_PREDICATES = {
    OntologyPredicate.GOVERNED_BY,
    OntologyPredicate.RELATED_TO,
    OntologyPredicate.ASSESSED_BY,
    OntologyPredicate.PERFORMED_BY,
}


@dataclass
class VerificationResult:
    """Result of a single triple LLM verification."""

    triple_id: str
    verified: bool          # True = keep, False = reject
    reason: str
    original_confidence: float


@dataclass
class VerifierStats:
    """Cumulative statistics from verify_triples() calls."""

    total_input: int = 0
    skipped_high_confidence: int = 0
    skipped_low_confidence: int = 0
    skipped_non_verified_predicate: int = 0
    verified_accepted: int = 0
    verified_rejected: int = 0


class PredicateVerifier:
    """LLM-based second stage verifier for borderline confidence triples.

    Only operates on triples that:
    1. Have a predicate in VERIFIED_PREDICATES
    2. Have confidence in [VERIFY_MIN_CONFIDENCE, VERIFY_MAX_CONFIDENCE)

    All other triples pass through unchanged.
    When no LLM is provided, all triples pass through (no-op).

    Public API:
        verify_triples(triples) -> (accepted_triples, rejected_triples)
        stats -> dict with cumulative run statistics
        reset_stats() -> resets stats to zero
    """

    def __init__(self, llm=None, prompt_manager=None, max_workers: int = 32):
        self.llm = llm
        self.prompt_manager = prompt_manager
        self.max_workers = max_workers
        self._stats = VerifierStats()

    def verify_triples(
        self, triples: list[OntologyTriple]
    ) -> tuple[list[OntologyTriple], list[OntologyTriple]]:
        """Verify borderline triples using LLM.

        Args:
            triples: Triples that passed the deterministic PredicateQualityFilter.

        Returns:
            Tuple of (accepted_triples, rejected_triples).
            If no LLM is configured, all triples are returned as accepted.
        """
        if not self.llm:
            # No LLM — pass everything through (conservative)
            self._stats.total_input += len(triples)
            self._stats.skipped_non_verified_predicate += len(triples)
            return list(triples), []

        to_verify: list[OntologyTriple] = []
        accepted: list[OntologyTriple] = []

        for triple in triples:
            self._stats.total_input += 1

            if triple.predicate not in VERIFIED_PREDICATES:
                self._stats.skipped_non_verified_predicate += 1
                accepted.append(triple)
            elif triple.confidence >= VERIFY_MAX_CONFIDENCE:
                self._stats.skipped_high_confidence += 1
                accepted.append(triple)
            elif triple.confidence < VERIFY_MIN_CONFIDENCE:
                self._stats.skipped_low_confidence += 1
                accepted.append(triple)
            else:
                to_verify.append(triple)

        if not to_verify:
            return accepted, []

        # Parallel LLM verification for all borderline triples
        verified_accepted: list[OntologyTriple] = []
        rejected: list[OntologyTriple] = []

        workers = max(1, min(len(to_verify), self.max_workers))
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(self._verify_one, triple): triple
                for triple in to_verify
            }
            for future in as_completed(futures):
                triple = futures[future]
                try:
                    result = future.result()
                except Exception as e:
                    logger.error(
                        f"Unexpected error verifying triple {triple.subject}:{triple.predicate.value}: {e} — accepting"
                    )
                    self._stats.verified_accepted += 1
                    verified_accepted.append(triple)
                    continue

                if result.verified:
                    self._stats.verified_accepted += 1
                    verified_accepted.append(triple)
                    logger.debug(
                        f"VERIFY ACCEPT {triple.predicate.value}: "
                        f"{triple.subject} → {triple.object} "
                        f"(conf={triple.confidence:.2f}): {result.reason}"
                    )
                else:
                    self._stats.verified_rejected += 1
                    rejected.append(triple)
                    logger.info(
                        f"VERIFY REJECT {triple.predicate.value}: "
                        f"{triple.subject} → {triple.object} "
                        f"(conf={triple.confidence:.2f}): {result.reason}"
                    )

        return accepted + verified_accepted, rejected

    def _verify_one(self, triple: OntologyTriple) -> VerificationResult:
        """LLM verification for a single borderline triple.

        Uses prompt_manager if available; falls back to inline prompt.
        On LLM error, accepts the triple (conservative).
        """
        triple_id = f"{triple.subject}:{triple.predicate.value}:{triple.object}"

        evidence = ""
        if triple.evidence_span and triple.evidence_span.text_snippet:
            evidence = triple.evidence_span.text_snippet

        try:
            if self.prompt_manager:
                try:
                    system_prompt = self.prompt_manager.get("predicate_verification", "system")
                    user_prompt = self.prompt_manager.render(
                        "predicate_verification",
                        "user",
                        subject=triple.subject,
                        subject_class=triple.subject_class.value,
                        predicate=triple.predicate.value,
                        object=triple.object,
                        object_class=triple.object_class.value,
                        evidence_text=evidence,
                    )
                except Exception:
                    system_prompt, user_prompt = self._build_inline_prompts(triple, evidence)
            else:
                system_prompt, user_prompt = self._build_inline_prompts(triple, evidence)

            try:
                response = self.llm.generate(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    max_tokens=100,
                    temperature=0.0,
                )
            except TypeError:
                # Backward compatibility for one-argument generate(prompt, **kwargs)
                response = self.llm.generate(
                    f"{system_prompt}\n\n{user_prompt}",
                    max_tokens=100,
                    temperature=0.0,
                )
            text = response.strip().upper()
            verified = text.startswith("YES")

            return VerificationResult(
                triple_id=triple_id,
                verified=verified,
                reason=response.strip(),
                original_confidence=triple.confidence,
            )

        except Exception as e:
            logger.warning(
                f"LLM error verifying {triple_id}: {e} — accepting (conservative)"
            )
            return VerificationResult(
                triple_id=triple_id,
                verified=True,
                reason=f"LLM error — accepting: {e}",
                original_confidence=triple.confidence,
            )

    def _build_inline_prompts(self, triple: OntologyTriple, evidence: str) -> tuple[str, str]:
        """Build protocol-compatible inline prompts when no prompt_manager is available."""
        system_prompt = (
            "You are an ontology triple verifier. Verify whether the relationship "
            "triple is CORRECT based solely on the provided evidence text."
        )
        user_prompt = (
            "Rules:\n"
            "- The evidence must DIRECTLY support the stated relationship\n"
            "- Do not accept triples based on domain knowledge or inference\n"
            "- Both entity names should appear in or near the evidence\n\n"
            f"Verify this triple:\n"
            f"Subject: {triple.subject} ({triple.subject_class.value})\n"
            f"Predicate: {triple.predicate.value}\n"
            f"Object: {triple.object} ({triple.object_class.value})\n"
            f'Evidence: "{evidence}"\n\n'
            "Is this triple CORRECT based ONLY on the evidence?\n"
            "Answer YES or NO followed by a brief reason."
        )
        return system_prompt, user_prompt

    @property
    def stats(self) -> dict:
        """Return cumulative statistics from all verify_triples() calls."""
        return {
            "total_input": self._stats.total_input,
            "skipped_high_confidence": self._stats.skipped_high_confidence,
            "skipped_low_confidence": self._stats.skipped_low_confidence,
            "skipped_non_verified_predicate": self._stats.skipped_non_verified_predicate,
            "verified_accepted": self._stats.verified_accepted,
            "verified_rejected": self._stats.verified_rejected,
        }

    def reset_stats(self) -> None:
        """Reset all cumulative statistics to zero."""
        self._stats = VerifierStats()
