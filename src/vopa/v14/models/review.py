"""Review workflow models — edit operations, impact reports, review state."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional


class ReviewState(str, Enum):
    """Package review state machine states."""
    DRAFT = "draft"
    REVIEW_READY = "review_ready"
    APPROVED = "approved"


# Legal transitions: from_state -> set of allowed to_states
LEGAL_TRANSITIONS = {
    ReviewState.DRAFT: {ReviewState.REVIEW_READY},
    ReviewState.REVIEW_READY: {ReviewState.DRAFT, ReviewState.APPROVED},
    ReviewState.APPROVED: {ReviewState.DRAFT},  # only via explicit unlock
}


class EditOperationType(str, Enum):
    """Supported edit operation types."""
    SPLIT_MODULE = "split_module"
    MERGE_MODULES = "merge_modules"
    MOVE_ENTITY = "move_entity"
    SET_MODULE_BLOOM_TARGET = "set_module_bloom_target"
    FORCE_INCLUDE_TOPIC = "force_include_topic"
    FORCE_EXCLUDE_TOPIC = "force_exclude_topic"
    REGENERATE_MODULE = "regenerate_module"
    RENAME_MODULE = "rename_module"
    REPLACE_BEAT_VISUAL_ASSET = "replace_beat_visual_asset"
    SUPPRESS_BEAT_VISUAL_ASSET = "suppress_beat_visual_asset"
    ENABLE_AUTO_BEAT_VISUAL_ASSET = "enable_auto_beat_visual_asset"


@dataclass
class EditOperation:
    """A typed edit operation with validated params.

    Attributes:
        operation: The type of edit operation.
        params: Operation-specific parameters (validated per type).
        actor: Who requested this edit.
        reason: Why this edit was made.
        timestamp: When the operation was created.
    """
    operation: EditOperationType
    params: dict = field(default_factory=dict)
    actor: str = ""
    reason: str = ""
    timestamp: datetime = field(default_factory=datetime.utcnow)

    def validate(self) -> list[str]:
        """Validate params for this operation type. Returns list of error messages."""
        errors = []
        op = self.operation
        p = self.params

        if op == EditOperationType.SPLIT_MODULE:
            if "module_idx" not in p:
                errors.append("split_module requires 'module_idx'")
            if "split_after_beat_idx" not in p:
                errors.append("split_module requires 'split_after_beat_idx'")

        elif op == EditOperationType.MERGE_MODULES:
            if "module_indices" not in p:
                errors.append("merge_modules requires 'module_indices'")
            elif not isinstance(p["module_indices"], list) or len(p["module_indices"]) < 2:
                errors.append("merge_modules requires at least 2 module indices")

        elif op == EditOperationType.MOVE_ENTITY:
            if "entity_id" not in p:
                errors.append("move_entity requires 'entity_id'")
            if "from_module_idx" not in p:
                errors.append("move_entity requires 'from_module_idx'")
            if "to_module_idx" not in p:
                errors.append("move_entity requires 'to_module_idx'")

        elif op == EditOperationType.SET_MODULE_BLOOM_TARGET:
            if "module_idx" not in p:
                errors.append("set_module_bloom_target requires 'module_idx'")
            if "bloom_level" not in p:
                errors.append("set_module_bloom_target requires 'bloom_level'")

        elif op == EditOperationType.FORCE_INCLUDE_TOPIC:
            if "entity_id" not in p:
                errors.append("force_include_topic requires 'entity_id'")

        elif op == EditOperationType.FORCE_EXCLUDE_TOPIC:
            if "entity_id" not in p:
                errors.append("force_exclude_topic requires 'entity_id'")
            if "module_idx" not in p:
                errors.append("force_exclude_topic requires 'module_idx'")

        elif op == EditOperationType.REGENERATE_MODULE:
            if "module_idx" not in p:
                errors.append("regenerate_module requires 'module_idx'")
            scope = p.get("regeneration_scope")
            valid_scopes = {
                "full_module",
                "intro",
                "objectives",
                "beats_subset",
                "assessment_context",
            }
            if scope is not None and scope not in valid_scopes:
                errors.append(
                    f"regenerate_module has invalid 'regeneration_scope': {scope}"
                )
            if scope == "beats_subset":
                target = p.get("target_beat_indices")
                if not isinstance(target, list) or not target:
                    errors.append(
                        "regenerate_module with beats_subset requires 'target_beat_indices'"
                    )
            elif p.get("target_beat_indices") is not None:
                errors.append(
                    "regenerate_module only allows 'target_beat_indices' for beats_subset"
                )

            rewrite_mode = p.get("rewrite_mode")
            valid_rewrite_modes = {
                "refine",
                "expand",
                "compress",
                "reframe",
                "simplify",
                "deepen",
            }
            if rewrite_mode is not None and rewrite_mode not in valid_rewrite_modes:
                errors.append(
                    f"regenerate_module has invalid 'rewrite_mode': {rewrite_mode}"
                )

            retrieval_scope = p.get("retrieval_scope")
            valid_retrieval_scopes = {
                "module_only",
                "module_plus_neighbors",
                "project_context",
            }
            if retrieval_scope is not None and retrieval_scope not in valid_retrieval_scopes:
                errors.append(
                    f"regenerate_module has invalid 'retrieval_scope': {retrieval_scope}"
                )

            preserve = p.get("preserve")
            valid_preserve = {
                "title",
                "objectives",
                "assessment",
                "notes",
                "speaker_notes",
            }
            if preserve is not None:
                if not isinstance(preserve, list):
                    errors.append("regenerate_module requires 'preserve' to be a list")
                else:
                    invalid_preserve = [
                        item for item in preserve if item not in valid_preserve
                    ]
                    if invalid_preserve:
                        errors.append(
                            "regenerate_module has invalid preserve fields: "
                            f"{invalid_preserve}"
                        )

            target_bloom = p.get("target_bloom_level")
            valid_bloom = {
                "remember",
                "understand",
                "apply",
                "analyze",
                "evaluate",
                "create",
            }
            if target_bloom is not None and target_bloom not in valid_bloom:
                errors.append(
                    f"regenerate_module has invalid 'target_bloom_level': {target_bloom}"
                )

        elif op == EditOperationType.RENAME_MODULE:
            if "module_idx" not in p:
                errors.append("rename_module requires 'module_idx'")
            if "new_title" not in p:
                errors.append("rename_module requires 'new_title'")

        elif op == EditOperationType.REPLACE_BEAT_VISUAL_ASSET:
            if "module_idx" not in p:
                errors.append("replace_beat_visual_asset requires 'module_idx'")
            if "beat_id" not in p:
                errors.append("replace_beat_visual_asset requires 'beat_id'")
            if "document_image_asset_id" not in p:
                errors.append("replace_beat_visual_asset requires 'document_image_asset_id'")

        elif op == EditOperationType.SUPPRESS_BEAT_VISUAL_ASSET:
            if "module_idx" not in p:
                errors.append("suppress_beat_visual_asset requires 'module_idx'")
            if "beat_id" not in p:
                errors.append("suppress_beat_visual_asset requires 'beat_id'")

        elif op == EditOperationType.ENABLE_AUTO_BEAT_VISUAL_ASSET:
            if "module_idx" not in p:
                errors.append("enable_auto_beat_visual_asset requires 'module_idx'")
            if "beat_id" not in p:
                errors.append("enable_auto_beat_visual_asset requires 'beat_id'")

        return errors


@dataclass
class ImpactReport:
    """Result of impact analysis for an edit operation.

    Attributes:
        operation: The edit that caused this impact.
        impacted_modules: Module indices affected.
        impacted_objectives: Objective IDs affected.
        impacted_beats: Beat IDs affected.
        impacted_assessment: Question IDs affected.
        safe_to_regenerate_scoped: Whether scoped regen is safe (vs full regen).
        reason: Explanation of impact.
    """
    operation: EditOperation
    impacted_modules: list[int] = field(default_factory=list)
    impacted_objectives: list[str] = field(default_factory=list)
    impacted_beats: list[str] = field(default_factory=list)
    impacted_assessment: list[str] = field(default_factory=list)
    safe_to_regenerate_scoped: bool = True
    reason: str = ""


@dataclass
class AuditEntry:
    """Single audit trail entry for a package edit.

    Attributes:
        timestamp: When the edit was applied.
        operation: The edit operation.
        target: What was changed (e.g. "module:0", "entity:e123").
        before_snapshot: Relevant state before the edit.
        after_snapshot: Relevant state after the edit.
        actor: Who made the change.
        reason: Why.
    """
    timestamp: datetime = field(default_factory=datetime.utcnow)
    operation: str = ""
    target: str = ""
    before_snapshot: dict = field(default_factory=dict)
    after_snapshot: dict = field(default_factory=dict)
    actor: str = ""
    reason: str = ""

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "operation": self.operation,
            "target": self.target,
            "before_snapshot": self.before_snapshot,
            "after_snapshot": self.after_snapshot,
            "actor": self.actor,
            "reason": self.reason,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AuditEntry":
        ts = data.get("timestamp", "")
        if isinstance(ts, str) and ts:
            try:
                timestamp = datetime.fromisoformat(ts)
            except Exception:
                timestamp = datetime.utcnow()
        else:
            timestamp = datetime.utcnow()
        return cls(
            timestamp=timestamp,
            operation=data.get("operation", ""),
            target=data.get("target", ""),
            before_snapshot=data.get("before_snapshot", {}),
            after_snapshot=data.get("after_snapshot", {}),
            actor=data.get("actor", ""),
            reason=data.get("reason", ""),
        )
