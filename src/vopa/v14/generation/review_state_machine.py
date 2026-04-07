"""Review State Machine — manages package review lifecycle."""

import logging
from datetime import datetime
from typing import Optional

from vopa.v14.models.review import (
    AuditEntry,
    EditOperation,
    EditOperationType,
    LEGAL_TRANSITIONS,
    ReviewState,
)
from vopa.v14.models.runtime import CoursePackage

logger = logging.getLogger(__name__)


class IllegalTransitionError(Exception):
    """Raised when an illegal state transition is attempted."""
    pass


class ApprovalLockError(Exception):
    """Raised when edits are attempted on an approved package."""
    pass


class ReviewStateMachine:
    """Manages review state, transitions, and audit trail for a CoursePackage.

    State is stored in package.generation_metadata["review"].
    """

    REVIEW_KEY = "review"

    def __init__(self, package: CoursePackage):
        self.package = package
        self._ensure_metadata()

    def _ensure_metadata(self):
        if not self.package.generation_metadata:
            self.package.generation_metadata = {}
        if self.REVIEW_KEY not in self.package.generation_metadata:
            self.package.generation_metadata[self.REVIEW_KEY] = {
                "state": ReviewState.DRAFT.value,
                "audit_log": [],
                "edit_log": [],
            }

    @property
    def state(self) -> ReviewState:
        meta = self.package.generation_metadata.get(self.REVIEW_KEY, {})
        return ReviewState(meta.get("state", ReviewState.DRAFT.value))

    @state.setter
    def state(self, new_state: ReviewState):
        self.package.generation_metadata[self.REVIEW_KEY]["state"] = new_state.value

    @property
    def audit_log(self) -> list[dict]:
        return self.package.generation_metadata[self.REVIEW_KEY].get("audit_log", [])

    @property
    def edit_log(self) -> list[dict]:
        return self.package.generation_metadata[self.REVIEW_KEY].get("edit_log", [])

    def transition(self, to_state: ReviewState, actor: str = "", reason: str = "") -> None:
        """Attempt a state transition. Raises IllegalTransitionError if not allowed."""
        current = self.state
        allowed = LEGAL_TRANSITIONS.get(current, set())

        if to_state not in allowed:
            raise IllegalTransitionError(
                f"Cannot transition from {current.value} to {to_state.value}. "
                f"Allowed transitions: {[s.value for s in allowed]}"
            )

        old_state = current.value
        self.state = to_state

        self._add_audit(
            operation=f"transition:{old_state}->{to_state.value}",
            target="package",
            before_snapshot={"state": old_state},
            after_snapshot={"state": to_state.value},
            actor=actor,
            reason=reason,
        )
        logger.info(f"Review state: {old_state} -> {to_state.value} (by {actor})")

    def submit_for_review(self, actor: str = "") -> None:
        """Move from DRAFT to REVIEW_READY."""
        self.transition(ReviewState.REVIEW_READY, actor=actor, reason="Submitted for review")

    def approve(self, actor: str = "") -> None:
        """Move from REVIEW_READY to APPROVED."""
        self.transition(ReviewState.APPROVED, actor=actor, reason="Approved")

    def unlock(self, actor: str = "", reason: str = "") -> None:
        """Move from APPROVED back to DRAFT (explicit unlock)."""
        self.transition(ReviewState.DRAFT, actor=actor, reason=reason or "Unlocked for editing")

    def request_changes(self, actor: str = "", reason: str = "") -> None:
        """Move from REVIEW_READY back to DRAFT."""
        self.transition(ReviewState.DRAFT, actor=actor, reason=reason or "Changes requested")

    def apply_edit(self, edit: EditOperation, before: dict, after: dict) -> None:
        """Record an edit and reset state to DRAFT if needed.

        Raises ApprovalLockError if package is APPROVED (must unlock first).
        """
        if self.state == ReviewState.APPROVED:
            raise ApprovalLockError(
                "Cannot edit an approved package. Call unlock() first."
            )

        # Validate the edit
        errors = edit.validate()
        if errors:
            raise ValueError(f"Invalid edit operation: {'; '.join(errors)}")

        # If in REVIEW_READY, go back to DRAFT
        if self.state == ReviewState.REVIEW_READY:
            self.state = ReviewState.DRAFT

        # Record in edit_log
        edit_entry = {
            "operation": edit.operation.value,
            "params": edit.params,
            "actor": edit.actor,
            "reason": edit.reason,
            "timestamp": edit.timestamp.isoformat(),
        }
        self.package.generation_metadata[self.REVIEW_KEY]["edit_log"].append(edit_entry)

        # Record in audit_log
        self._add_audit(
            operation=edit.operation.value,
            target=self._edit_target(edit),
            before_snapshot=before,
            after_snapshot=after,
            actor=edit.actor,
            reason=edit.reason,
        )

    def _edit_target(self, edit: EditOperation) -> str:
        """Build a human-readable target string from an edit operation."""
        p = edit.params
        op = edit.operation
        if op == EditOperationType.SPLIT_MODULE:
            return f"module:{p.get('module_idx', '?')}"
        if op == EditOperationType.MERGE_MODULES:
            return f"modules:{p.get('module_indices', [])}"
        if op == EditOperationType.MOVE_ENTITY:
            return f"entity:{p.get('entity_id', '?')}"
        if op == EditOperationType.SET_MODULE_BLOOM_TARGET:
            return f"module:{p.get('module_idx', '?')}"
        if op in (EditOperationType.FORCE_INCLUDE_TOPIC, EditOperationType.FORCE_EXCLUDE_TOPIC):
            return f"entity:{p.get('entity_id', '?')}"
        if op == EditOperationType.REGENERATE_MODULE:
            return f"module:{p.get('module_idx', '?')}"
        if op in {
            EditOperationType.REPLACE_BEAT_VISUAL_ASSET,
            EditOperationType.SUPPRESS_BEAT_VISUAL_ASSET,
            EditOperationType.ENABLE_AUTO_BEAT_VISUAL_ASSET,
        }:
            return f"beat:{p.get('beat_id', '?')}"
        return "unknown"

    def _add_audit(self, operation: str, target: str, before_snapshot: dict,
                   after_snapshot: dict, actor: str, reason: str) -> None:
        entry = AuditEntry(
            operation=operation,
            target=target,
            before_snapshot=before_snapshot,
            after_snapshot=after_snapshot,
            actor=actor,
            reason=reason,
        )
        self.package.generation_metadata[self.REVIEW_KEY]["audit_log"].append(entry.to_dict())
