"""Admin compiler: applies structured admin instructions to generation artifacts."""

from __future__ import annotations

import logging
from copy import deepcopy
from datetime import datetime

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.models.admin import AdminInstructions
from vopa.v14.models.blueprint import CourseBlueprint, ResolvedScope

logger = logging.getLogger(__name__)


class AdminCompiler:
    """Applies admin overrides to scope, entities, and blueprint."""

    def __init__(self, ckb: CompanyKnowledgeBase) -> None:
        self.ckb = ckb

    def apply_to_scope(
        self,
        instructions: AdminInstructions,
        scope: ResolvedScope,
    ) -> ResolvedScope:
        """Apply include/exclude overrides to resolved scope."""
        updated = ResolvedScope(
            included_entity_ids=list(scope.included_entity_ids),
            excluded_entity_ids=list(scope.excluded_entity_ids),
            context_entity_ids=list(scope.context_entity_ids),
            prerequisite_entity_ids=list(scope.prerequisite_entity_ids),
        )

        included = set(updated.included_entity_ids)
        excluded = set(updated.excluded_entity_ids)

        for name in instructions.force_include_entities:
            entity = self.ckb.find_entity_by_name(name)
            if not entity:
                logger.warning("Admin force_include entity not found: %s", name)
                continue
            included.add(entity.id)
            excluded.discard(entity.id)

        for name in instructions.force_exclude_entities:
            entity = self.ckb.find_entity_by_name(name)
            if not entity:
                logger.warning("Admin force_exclude entity not found: %s", name)
                continue
            included.discard(entity.id)
            excluded.add(entity.id)

        updated.included_entity_ids = sorted(included)
        updated.excluded_entity_ids = sorted(excluded)
        return updated

    def apply_bloom_overrides(self, instructions: AdminInstructions) -> None:
        """Apply per-entity Bloom overrides in-place on CKB entities."""
        for entity_name, bloom_level in instructions.bloom_overrides.items():
            entity = self.ckb.find_entity_by_name(entity_name)
            if not entity:
                logger.warning("Admin bloom_override entity not found: %s", entity_name)
                continue
            setattr(entity, "bloom_level", bloom_level)

    def apply_to_blueprint(
        self,
        instructions: AdminInstructions,
        blueprint: CourseBlueprint,
    ) -> CourseBlueprint:
        """Apply module-level structural overrides to a generated blueprint."""
        amended = deepcopy(blueprint)

        if instructions.module_assignments:
            self._apply_module_assignments(instructions, amended)

        if instructions.max_modules_override:
            self._apply_max_modules(instructions.max_modules_override, amended)

        if instructions.duration_override:
            self._apply_duration_override(instructions.duration_override, amended)

        return amended

    def _apply_module_assignments(
        self,
        instructions: AdminInstructions,
        blueprint: CourseBlueprint,
    ) -> None:
        for entity_name, target_idx in instructions.module_assignments.items():
            if target_idx < 0 or target_idx >= len(blueprint.modules):
                logger.warning(
                    "Admin module assignment out of range for '%s': %s",
                    entity_name,
                    target_idx,
                )
                continue

            entity = self.ckb.find_entity_by_name(entity_name)
            if not entity:
                logger.warning("Admin module assignment entity not found: %s", entity_name)
                continue

            for module in blueprint.modules:
                if entity.id in module.entity_ids:
                    module.entity_ids = [eid for eid in module.entity_ids if eid != entity.id]

            target_module = blueprint.modules[target_idx]
            if entity.id not in target_module.entity_ids:
                target_module.entity_ids.append(entity.id)

            self._add_amendment(
                blueprint,
                "module_assignment",
                {
                    "entity_name": entity_name,
                    "entity_id": entity.id,
                    "target_module_index": target_idx,
                },
            )

    def _apply_max_modules(self, max_modules: int, blueprint: CourseBlueprint) -> None:
        if max_modules < 1:
            return
        if max_modules >= len(blueprint.modules):
            return

        kept = blueprint.modules[:max_modules]
        overflow = blueprint.modules[max_modules:]
        for module in overflow:
            for entity_id in module.entity_ids:
                if entity_id not in kept[-1].entity_ids:
                    kept[-1].entity_ids.append(entity_id)

        for idx, module in enumerate(kept, start=1):
            module.sequence_order = idx

        blueprint.modules = kept
        self._add_amendment(
            blueprint,
            "max_modules_override",
            {"max_modules": max_modules},
        )

    def _apply_duration_override(self, duration_override: int, blueprint: CourseBlueprint) -> None:
        if duration_override < 1 or not blueprint.modules:
            return

        current_total = sum(m.estimated_duration_minutes for m in blueprint.modules)
        if current_total <= 0:
            each = max(1, duration_override // len(blueprint.modules))
            for module in blueprint.modules:
                module.estimated_duration_minutes = each
            blueprint.estimated_duration_minutes = each * len(blueprint.modules)
            self._add_amendment(
                blueprint,
                "duration_override",
                {"duration_minutes": duration_override},
            )
            return

        scale = duration_override / current_total
        for module in blueprint.modules:
            module.estimated_duration_minutes = max(
                1,
                int(round(module.estimated_duration_minutes * scale)),
            )

        blueprint.estimated_duration_minutes = sum(
            m.estimated_duration_minutes for m in blueprint.modules
        )
        self._add_amendment(
            blueprint,
            "duration_override",
            {"duration_minutes": duration_override},
        )

    @staticmethod
    def _add_amendment(blueprint: CourseBlueprint, action: str, details: dict) -> None:
        if hasattr(blueprint, "add_amendment"):
            blueprint.add_amendment(action, details)
            return

        amendments = list(getattr(blueprint, "amendments", []))
        amendments.append(
            {
                "timestamp": datetime.utcnow().isoformat(),
                "action": action,
                "details": details,
            }
        )
        setattr(blueprint, "amendments", amendments)
