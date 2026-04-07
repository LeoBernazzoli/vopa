"""Impact Graph — dependency analysis for selective regeneration."""

import logging
from dataclasses import dataclass, field

from vopa.v14.models.enums import BeatType
from vopa.v14.models.review import EditOperation, EditOperationType, ImpactReport
from vopa.v14.models.runtime import CoursePackage

logger = logging.getLogger(__name__)


class ImpactAnalyzer:
    """Analyzes which parts of a CoursePackage are impacted by an edit operation.

    Builds an internal dependency graph:
    - module contains objectives
    - objectives covered by beats (via entity_id overlap)
    - objectives assessed by questions (via objective_id link)

    Then traces impact from the edit to all affected nodes.
    """

    def analyze(self, package: CoursePackage, edit: EditOperation) -> ImpactReport:
        """Compute impact of an edit operation on the package."""
        dispatch = {
            EditOperationType.SPLIT_MODULE: self._impact_split_module,
            EditOperationType.MERGE_MODULES: self._impact_merge_modules,
            EditOperationType.MOVE_ENTITY: self._impact_move_entity,
            EditOperationType.SET_MODULE_BLOOM_TARGET: self._impact_set_bloom,
            EditOperationType.FORCE_INCLUDE_TOPIC: self._impact_force_include,
            EditOperationType.FORCE_EXCLUDE_TOPIC: self._impact_force_exclude,
            EditOperationType.REGENERATE_MODULE: self._impact_regenerate_module,
            EditOperationType.REPLACE_BEAT_VISUAL_ASSET: self._impact_visual_asset_edit,
            EditOperationType.SUPPRESS_BEAT_VISUAL_ASSET: self._impact_visual_asset_edit,
            EditOperationType.ENABLE_AUTO_BEAT_VISUAL_ASSET: self._impact_visual_asset_edit,
        }
        handler = dispatch.get(edit.operation)
        if handler is None:
            return ImpactReport(
                operation=edit,
                safe_to_regenerate_scoped=False,
                reason=f"Unknown operation type: {edit.operation}",
            )
        return handler(package, edit)

    # ── Per-operation handlers ──

    def _impact_split_module(
        self, pkg: CoursePackage, edit: EditOperation
    ) -> ImpactReport:
        idx = edit.params.get("module_idx", -1)
        module_impacts = [idx]
        obj_ids, beat_ids, q_ids = self._all_ids_for_modules(pkg, module_impacts)
        return ImpactReport(
            operation=edit,
            impacted_modules=module_impacts,
            impacted_objectives=obj_ids,
            impacted_beats=beat_ids,
            impacted_assessment=q_ids,
            safe_to_regenerate_scoped=True,
            reason=f"Split affects module {idx} only",
        )

    def _impact_merge_modules(
        self, pkg: CoursePackage, edit: EditOperation
    ) -> ImpactReport:
        indices = edit.params.get("module_indices", [])
        obj_ids, beat_ids, q_ids = self._all_ids_for_modules(pkg, indices)
        return ImpactReport(
            operation=edit,
            impacted_modules=list(indices),
            impacted_objectives=obj_ids,
            impacted_beats=beat_ids,
            impacted_assessment=q_ids,
            safe_to_regenerate_scoped=True,
            reason=f"Merge affects modules {indices}",
        )

    def _impact_move_entity(
        self, pkg: CoursePackage, edit: EditOperation
    ) -> ImpactReport:
        from_idx = edit.params.get("from_module_idx", -1)
        to_idx = edit.params.get("to_module_idx", -1)
        entity_id = edit.params.get("entity_id", "")

        module_impacts = sorted(set([from_idx, to_idx]))

        # Find specific beats/objectives involving this entity
        obj_ids: list[str] = []
        beat_ids: list[str] = []
        q_ids: list[str] = []
        for mi in module_impacts:
            if 0 <= mi < len(pkg.modules):
                mod = pkg.modules[mi]
                for obj in mod.objectives:
                    if entity_id in (obj.entity_ids or []):
                        obj_ids.append(obj.id)
                beats = mod.skeleton.beats if mod.skeleton else []
                for b in beats:
                    if entity_id in (b.entity_ids or []):
                        beat_ids.append(b.id)
                if mod.assessment:
                    for q in mod.assessment.questions or []:
                        if q.objective_id and q.objective_id in obj_ids:
                            q_ids.append(q.id)

        return ImpactReport(
            operation=edit,
            impacted_modules=module_impacts,
            impacted_objectives=obj_ids,
            impacted_beats=beat_ids,
            impacted_assessment=q_ids,
            safe_to_regenerate_scoped=True,
            reason=f"Move entity {entity_id} affects modules {module_impacts}",
        )

    def _impact_set_bloom(
        self, pkg: CoursePackage, edit: EditOperation
    ) -> ImpactReport:
        idx = edit.params.get("module_idx", -1)
        obj_ids, beat_ids, q_ids = self._all_ids_for_modules(pkg, [idx])
        return ImpactReport(
            operation=edit,
            impacted_modules=[idx],
            impacted_objectives=obj_ids,
            impacted_beats=beat_ids,
            impacted_assessment=q_ids,
            safe_to_regenerate_scoped=True,
            reason=f"Bloom change affects module {idx}",
        )

    def _impact_force_include(
        self, pkg: CoursePackage, edit: EditOperation
    ) -> ImpactReport:
        target_idx = edit.params.get("module_idx", len(pkg.modules) - 1)
        obj_ids, beat_ids, q_ids = self._all_ids_for_modules(pkg, [target_idx])
        return ImpactReport(
            operation=edit,
            impacted_modules=[target_idx],
            impacted_objectives=obj_ids,
            impacted_beats=beat_ids,
            impacted_assessment=q_ids,
            safe_to_regenerate_scoped=True,
            reason=f"Force include affects module {target_idx}",
        )

    def _impact_force_exclude(
        self, pkg: CoursePackage, edit: EditOperation
    ) -> ImpactReport:
        idx = edit.params.get("module_idx", -1)
        entity_id = edit.params.get("entity_id", "")
        obj_ids: list[str] = []
        beat_ids: list[str] = []
        q_ids: list[str] = []
        if 0 <= idx < len(pkg.modules):
            mod = pkg.modules[idx]
            for obj in mod.objectives:
                if entity_id in (obj.entity_ids or []):
                    obj_ids.append(obj.id)
            beats = mod.skeleton.beats if mod.skeleton else []
            for b in beats:
                if entity_id in (b.entity_ids or []):
                    beat_ids.append(b.id)
            if mod.assessment:
                for q in mod.assessment.questions or []:
                    if q.objective_id and q.objective_id in obj_ids:
                        q_ids.append(q.id)

        return ImpactReport(
            operation=edit,
            impacted_modules=[idx],
            impacted_objectives=obj_ids,
            impacted_beats=beat_ids,
            impacted_assessment=q_ids,
            safe_to_regenerate_scoped=True,
            reason=f"Force exclude entity {entity_id} from module {idx}",
        )

    def _impact_regenerate_module(
        self, pkg: CoursePackage, edit: EditOperation
    ) -> ImpactReport:
        idx = edit.params.get("module_idx", -1)
        scope = str(edit.params.get("regeneration_scope") or "full_module")
        obj_ids, beat_ids, q_ids = self._all_ids_for_modules(pkg, [idx])
        if scope == "beats_subset" and 0 <= idx < len(pkg.modules):
            module = pkg.modules[idx]
            target_indices = set(edit.params.get("target_beat_indices") or [])
            beat_ids = [
                beat.id
                for beat in module.skeleton.beats
                if beat.sequence in target_indices
            ]
        elif scope == "intro":
            beat_ids = []
            q_ids = []
        elif scope == "objectives":
            beat_ids = []
            q_ids = []
        elif scope == "assessment_context":
            beat_ids = []
        return ImpactReport(
            operation=edit,
            impacted_modules=[idx],
            impacted_objectives=obj_ids,
            impacted_beats=beat_ids,
            impacted_assessment=q_ids,
            safe_to_regenerate_scoped=True,
            reason=f"{scope} regeneration of module {idx}",
        )

    def _impact_visual_asset_edit(
        self, pkg: CoursePackage, edit: EditOperation
    ) -> ImpactReport:
        idx = edit.params.get("module_idx", -1)
        beat_id = str(edit.params.get("beat_id", ""))
        return ImpactReport(
            operation=edit,
            impacted_modules=[idx],
            impacted_objectives=[],
            impacted_beats=[beat_id] if beat_id else [],
            impacted_assessment=[],
            safe_to_regenerate_scoped=True,
            reason=f"Visual asset edit on beat {beat_id}",
        )

    # ── Helpers ──

    def _all_ids_for_modules(
        self, pkg: CoursePackage, indices: list[int]
    ) -> tuple[list[str], list[str], list[str]]:
        """Collect all objective IDs, beat IDs, and question IDs for given module indices."""
        obj_ids: list[str] = []
        beat_ids: list[str] = []
        q_ids: list[str] = []
        for i in indices:
            if 0 <= i < len(pkg.modules):
                mod = pkg.modules[i]
                for obj in mod.objectives:
                    obj_ids.append(obj.id)
                beats = mod.skeleton.beats if mod.skeleton else []
                for b in beats:
                    beat_ids.append(b.id)
                if mod.assessment:
                    for q in mod.assessment.questions or []:
                        q_ids.append(q.id)
        return obj_ids, beat_ids, q_ids
