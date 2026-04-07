"""
WS5 Phase 1: Serving policy enforcement.

Phase 1 Policy:
- ONLY known territory + SHACL-validated triples are served
- Unknown/candidate triples are EXCLUDED
- Trust SHACL validation (no duplication)
- Conservative: no auto-generation of symmetric relations

This module provides filtering logic for chat/lookup layers.
"""

from dataclasses import dataclass
from typing import Any


@dataclass
class Triple:
    """RDF triple representation."""

    subject: str
    predicate: str
    object: str
    metadata: dict[str, Any] | None = None


@dataclass
class ServingDecision:
    """Decision on whether a triple should be served."""

    servable: bool
    reason: str
    territory: str  # known, unknown, candidate
    shacl_validated: bool
    blocking_violations: list[str]  # BC codes
    warning_violations: list[str]  # WC codes


class ServingPolicyEnforcer:
    """
    Enforces Phase 1 serving policy: known + SHACL-validated only.

    Phase 1 Rules:
    1. Triple must be in known territory (not unknown/candidate)
    2. Triple must pass all 11 blocking SHACL constraints
    3. Warning violations (WC) are logged but non-blocking
    4. No symmetric relation auto-generation

    Phase 2 Flags (inactive):
    - dual_mode_enabled: False
    - kill_switch_active: False
    - candidate_serving_enabled: False
    """

    def __init__(self):
        """Initialize serving policy enforcer for Phase 1."""
        # Phase 2 readiness flags (all inactive in Phase 1)
        self.dual_mode_enabled = False
        self.kill_switch_active = False
        self.candidate_serving_enabled = False

    def is_servable(
        self,
        triple: Triple | dict[str, Any],
        territory: str = "known",
        shacl_validated: bool = False,
        blocking_violations: list[str] | None = None,
        warning_violations: list[str] | None = None,
    ) -> ServingDecision:
        """
        Determine if a triple should be served under Phase 1 policy.

        Args:
            triple: RDF triple (Triple or dict with metadata)
            territory: Territory classification (known, unknown, candidate)
            shacl_validated: Whether triple passed all blocking SHACL constraints
            blocking_violations: List of blocking constraint codes that failed (BC*)
            warning_violations: List of warning constraint codes that failed (WC*)

        Returns:
            ServingDecision with verdict and reasoning
        """
        blocking_violations = blocking_violations or []
        warning_violations = warning_violations or []

        # Phase 1 Policy:
        # 1. Must be known territory
        if territory != "known":
            return ServingDecision(
                servable=False,
                reason=f"Phase 1 policy: {territory} territory not served (known only)",
                territory=territory,
                shacl_validated=shacl_validated,
                blocking_violations=blocking_violations,
                warning_violations=warning_violations,
            )

        # 2. Must pass all blocking SHACL constraints
        if not shacl_validated or blocking_violations:
            violation_summary = ", ".join(blocking_violations) if blocking_violations else "unknown"
            return ServingDecision(
                servable=False,
                reason=f"Phase 1 policy: SHACL validation failed (blocking: {violation_summary})",
                territory=territory,
                shacl_validated=False,
                blocking_violations=blocking_violations,
                warning_violations=warning_violations,
            )

        # 3. Passed all checks - servable!
        # Note: warning violations are logged but non-blocking
        reason = "Servable: known territory + SHACL validated"
        if warning_violations:
            reason += f" (warnings: {', '.join(warning_violations)})"

        return ServingDecision(
            servable=True,
            reason=reason,
            territory=territory,
            shacl_validated=True,
            blocking_violations=[],
            warning_violations=warning_violations,
        )

    def filter_servable_triples(
        self,
        triples: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """
        Filter triples into servable and non-servable lists.

        Args:
            triples: List of triples with metadata including:
                - territory: str
                - shacl_validated: bool
                - blocking_violations: list[str]
                - warning_violations: list[str]

        Returns:
            Tuple of (servable_triples, excluded_triples)
        """
        servable = []
        excluded = []

        for triple_data in triples:
            decision = self.is_servable(
                triple=triple_data,
                territory=triple_data.get("territory", "unknown"),
                shacl_validated=triple_data.get("shacl_validated", False),
                blocking_violations=triple_data.get("blocking_violations"),
                warning_violations=triple_data.get("warning_violations"),
            )

            if decision.servable:
                servable.append(triple_data)
            else:
                excluded.append({**triple_data, "exclusion_reason": decision.reason})

        return servable, excluded


# Kill-switch skeleton (Phase 2)
# Inactive in Phase 1, but structure present for future upgrade


@dataclass
class KillSwitchConfig:
    """
    Kill-switch configuration for Phase 2 emergency fallback.

    In Phase 2, if quality metrics drop below thresholds:
    - Automatically disable candidate serving
    - Fall back to Phase 1 policy (known + SHACL only)
    - Alert admin

    Phase 1: All inactive (disabled=True, thresholds=0.0)
    """

    enabled: bool = False
    min_automation_rate: float = 0.0  # Phase 2: 0.85
    min_serving_quality: float = 0.0  # Phase 2: 0.85
    max_blocking_violation_rate: float = 1.0  # Phase 2: 0.15

    def should_trigger(
        self,
        automation_rate: float,
        serving_quality: float,
        blocking_violation_rate: float,
    ) -> bool:
        """Check if kill-switch should trigger based on metrics."""
        if not self.enabled:
            return False

        if automation_rate < self.min_automation_rate:
            return True
        if serving_quality < self.min_serving_quality:
            return True
        if blocking_violation_rate > self.max_blocking_violation_rate:
            return True

        return False


def create_serving_policy_enforcer() -> ServingPolicyEnforcer:
    """Factory function to create Phase 1 serving policy enforcer."""
    return ServingPolicyEnforcer()


def create_kill_switch_config() -> KillSwitchConfig:
    """Factory function to create Phase 1 kill-switch config (inactive)."""
    return KillSwitchConfig(enabled=False)
