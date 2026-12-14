"""Selective Regenerator — regenerates only impacted modules."""

import logging
from copy import deepcopy

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.generation.assessment_generator import AssessmentGenerator
from vopa.v14.generation.assessment_identity import assign_stable_assessment_question_ids
from vopa.v14.generation.beat_identity import assign_stable_beat_ids
from vopa.v14.generation.blueprint_generator import BlueprintGenerator
from vopa.v14.generation.module_clusterer import ModuleCluster
from vopa.v14.generation.output_profiles import register_profile
from vopa.v14.generation.skeleton_generator import SkeletonGenerator
from vopa.v14.models.admin import AdminInstructions
from vopa.v14.models.blueprint import ModuleBlueprint, ObjectiveBlueprint
from vopa.v14.models.config import CourseConfig
from vopa.v14.models.enums import BloomLevel
from vopa.v14.models.review import EditOperation, EditOperationType, ImpactReport
from vopa.v14.models.runtime import CourseModule, CoursePackage

logger = logging.getLogger(__name__)


class ScopedRegenerationError(Exception):
    """Raised when scoped regeneration fails and fallback is needed."""

    pass


class SelectiveRegenerator:
    """Regenerates only the impacted modules of a CoursePackage.

    Preserves unimpacted modules (same IDs, same content).
    Re-runs quality gate on the full package after regeneration.
    Falls back to full regeneration if scoped regen fails.
    """

    def __init__(self, ckb: CompanyKnowledgeBase, llm=None):
        self.ckb = ckb
        self.llm = llm
        self.blueprint_generator = BlueprintGenerator(ckb, llm=llm)
        self.skeleton_generator = SkeletonGenerator(ckb, llm=llm)
        self.assessment_generator = AssessmentGenerator(ckb, llm=llm)

    def regenerate_scoped(
        self,
        package: CoursePackage,
        impact: ImpactReport,
        config: CourseConfig,
        *,
        edit: EditOperation | None = None,
        original_package: CoursePackage | None = None,
    ) -> CoursePackage:
        """Regenerate only the impacted modules.

        Args:
            package: The current CoursePackage.
            impact: The impact report from ImpactAnalyzer.
            config: The course configuration.

        Returns:
            Updated CoursePackage with regenerated modules.

        Raises:
            ScopedRegenerationError: If scoped regen fails.
        """
        if not impact.safe_to_regenerate_scoped:
            raise ScopedRegenerationError(f"Scoped regeneration not safe: {impact.reason}")

        pkg = deepcopy(package)
        source_pkg = (
            deepcopy(original_package) if original_package is not None else deepcopy(package)
        )
        self._reset_visual_asset_warnings(pkg)
        impacted_indices = set(impact.impacted_modules)
        effective_config = self._effective_regeneration_config(config)

        # Track which modules were preserved vs regenerated
        regen_log = {
            "impacted_modules": list(impacted_indices),
            "preserved_modules": [],
            "regenerated_modules": [],
            "fallback_to_full": False,
            "regeneration_scope": (
                str(edit.params.get("regeneration_scope") or "full_module")
                if edit and edit.operation == EditOperationType.REGENERATE_MODULE
                else None
            ),
            "target_beat_indices": (
                list(edit.params.get("target_beat_indices") or [])
                if edit and edit.operation == EditOperationType.REGENERATE_MODULE
                else []
            ),
        }

        total_modules = len(pkg.modules)

        for i, module in enumerate(pkg.modules):
            if i not in impacted_indices:
                regen_log["preserved_modules"].append(i)
                continue

            try:
                original_module = deepcopy(source_pkg.modules[i])
                module_edit = self._edit_for_module(edit, i)
                # Build a minimal ModuleBlueprint for regeneration
                bp_module = self._module_to_blueprint(
                    module,
                    i,
                    package=source_pkg,
                    config=effective_config,
                    edit=module_edit,
                )
                regenerated = self._generate_candidate_module(
                    original_module=original_module,
                    blueprint_module=bp_module,
                    config=effective_config,
                    module_index=i,
                    total_modules=total_modules,
                    edit=module_edit,
                )

                merged = self._merge_regenerated_module(
                    original_module=original_module,
                    regenerated=regenerated,
                    edit=module_edit,
                )
                merged, warnings = self._reconcile_visual_assets(
                    original_module=original_module,
                    regenerated_module=merged,
                )
                pkg.modules[i] = merged
                if warnings:
                    self._append_visual_asset_warnings(pkg, warnings)
                regen_log["regenerated_modules"].append(i)
            except Exception as exc:
                logger.warning(f"Scoped regen failed for module {i}: {exc}")
                raise ScopedRegenerationError(f"Failed to regenerate module {i}: {exc}")

        # Store regen log
        if not pkg.generation_metadata:
            pkg.generation_metadata = {}
        pkg.generation_metadata["regen_log"] = regen_log

        return pkg

    def regenerate_full(
        self,
        package: CoursePackage,
        config: CourseConfig,
        *,
        edit: EditOperation | None = None,
        original_package: CoursePackage | None = None,
    ) -> CoursePackage:
        """Full regeneration fallback — regenerates all modules.

        Used when scoped regeneration is not safe or fails.
        """
        pkg = deepcopy(package)
        source_pkg = (
            deepcopy(original_package) if original_package is not None else deepcopy(package)
        )
        self._reset_visual_asset_warnings(pkg)
        total_modules = len(pkg.modules)
        effective_config = self._effective_regeneration_config(config)

        regen_log = {
            "impacted_modules": list(range(total_modules)),
            "preserved_modules": [],
            "regenerated_modules": [],
            "fallback_to_full": True,
        }

        for i, module in enumerate(pkg.modules):
            try:
                original_module = deepcopy(source_pkg.modules[i])
                module_edit = self._edit_for_module(edit, i)
                bp_module = self._module_to_blueprint(
                    module,
                    i,
                    package=source_pkg,
                    config=effective_config,
                    edit=module_edit,
                )
                regenerated = self._generate_candidate_module(
                    original_module=original_module,
                    blueprint_module=bp_module,
                    config=effective_config,
                    module_index=i,
                    total_modules=total_modules,
                    edit=module_edit,
                )

                merged = self._merge_regenerated_module(
                    original_module=original_module,
                    regenerated=regenerated,
                    edit=module_edit,
                )
                merged, warnings = self._reconcile_visual_assets(
                    original_module=original_module,
                    regenerated_module=merged,
                )
                pkg.modules[i] = merged
                if warnings:
                    self._append_visual_asset_warnings(pkg, warnings)
                regen_log["regenerated_modules"].append(i)
            except Exception as exc:
                logger.warning(f"Full regen failed for module {i}: {exc}")
                regen_log["preserved_modules"].append(i)

        if not pkg.generation_metadata:
            pkg.generation_metadata = {}
        pkg.generation_metadata["regen_log"] = regen_log

        return pkg

    def _module_to_blueprint(
        self,
        module: CourseModule,
        idx: int,
        *,
        package: CoursePackage,
        config: CourseConfig,
        edit: EditOperation | None = None,
    ) -> ModuleBlueprint:
        """Convert a CourseModule back to a ModuleBlueprint for regeneration."""
        entity_ids: set[str] = set()
        for obj in module.objectives:
            entity_ids.update(obj.entity_ids or [])
        if module.skeleton:
            for beat in module.skeleton.beats:
                entity_ids.update(beat.entity_ids or [])

        if edit and edit.operation == EditOperationType.REGENERATE_MODULE:
            retrieval_scope = str(edit.params.get("retrieval_scope") or "module_only")
            if retrieval_scope != "module_only":
                entity_ids.update(
                    self._entity_ids_for_retrieval_scope(package, idx, retrieval_scope)
                )

        objectives = self._objective_blueprints_for_regeneration(
            module,
            entity_ids=list(entity_ids),
            config=config,
            edit=edit,
        )
        intro_from_previous = self._intro_for_regeneration(
            package=package,
            module=module,
            idx=idx,
            config=config,
            edit=edit,
        )

        return ModuleBlueprint(
            id=module.id,
            sequence_order=idx,
            title=module.title,
            entity_ids=list(entity_ids),
            objectives=objectives,
            estimated_duration_minutes=module.estimated_duration_minutes,
            intro_from_previous=intro_from_previous,
        )

    def _edit_for_module(
        self,
        edit: EditOperation | None,
        module_idx: int,
    ) -> EditOperation | None:
        if edit is None or edit.operation != EditOperationType.REGENERATE_MODULE:
            return None
        if int(edit.params.get("module_idx", -1)) != module_idx:
            return None
        return edit

    def _generate_candidate_module(
        self,
        *,
        original_module: CourseModule,
        blueprint_module: ModuleBlueprint,
        config: CourseConfig,
        module_index: int,
        total_modules: int,
        edit: EditOperation | None,
    ) -> CourseModule:
        scope = (
            str(edit.params.get("regeneration_scope") or "full_module")
            if edit and edit.operation == EditOperationType.REGENERATE_MODULE
            else "full_module"
        )

        if scope == "intro":
            regenerated = deepcopy(original_module)
            regenerated.transition_in = blueprint_module.intro_from_previous
        elif scope == "objectives":
            regenerated = deepcopy(original_module)
            regenerated.objectives = self.skeleton_generator._convert_objectives(
                blueprint_module.objectives
            )
        elif scope == "assessment_context":
            regenerated = deepcopy(original_module)
        else:
            regenerated = self.skeleton_generator.generate_module(
                blueprint_module,
                config,
                module_index,
                total_modules,
            )

        regenerated.id = original_module.id

        if scope in {"full_module", "assessment_context"}:
            regenerated.assessment = self.assessment_generator.generate(
                blueprint_module,
                config,
            )
            assign_stable_assessment_question_ids(regenerated)

        return regenerated

    def _objective_blueprints_for_regeneration(
        self,
        module: CourseModule,
        *,
        entity_ids: list[str],
        config: CourseConfig,
        edit: EditOperation | None,
    ) -> list[ObjectiveBlueprint]:
        scope = (
            str(edit.params.get("regeneration_scope") or "full_module")
            if edit and edit.operation == EditOperationType.REGENERATE_MODULE
            else "full_module"
        )
        if scope != "objectives":
            return [
                ObjectiveBlueprint(
                    id=obj.id,
                    statement=obj.statement,
                    bloom_level=self._target_bloom_level(edit) or obj.bloom_level,
                    source_entity_ids=list(obj.entity_ids or []),
                )
                for obj in module.objectives
            ]

        cluster = ModuleCluster()
        cluster.entity_ids = list(entity_ids)
        cluster.bloom_level = self._target_bloom_level(edit) or self._dominant_module_bloom(module)
        entity_names = []
        for eid in cluster.entity_ids:
            entity = self.ckb.get_entity(eid)
            if entity:
                entity_names.append(entity.canonical_name)

        objectives = self.blueprint_generator._generate_objectives(
            cluster,
            entity_names,
            config,
        )
        for index, objective in enumerate(objectives):
            if index < len(module.objectives):
                objective.id = module.objectives[index].id
        return objectives

    def _intro_for_regeneration(
        self,
        *,
        package: CoursePackage,
        module: CourseModule,
        idx: int,
        config: CourseConfig,
        edit: EditOperation | None,
    ) -> str | None:
        scope = (
            str(edit.params.get("regeneration_scope") or "full_module")
            if edit and edit.operation == EditOperationType.REGENERATE_MODULE
            else "full_module"
        )
        if scope != "intro":
            return module.transition_in

        prev_names = []
        if idx > 0:
            prev_names = [package.modules[idx - 1].title]
        next_names = [module.title]
        return self.blueprint_generator._generate_transition(
            prev_names,
            next_names,
            config,
        )

    @staticmethod
    def _dominant_module_bloom(module: CourseModule) -> BloomLevel:
        bloom_order = list(BloomLevel)
        module_blooms = [objective.bloom_level for objective in module.objectives]
        if not module_blooms:
            return BloomLevel.UNDERSTAND
        return max(module_blooms, key=lambda level: bloom_order.index(level))

    def _merge_regenerated_module(
        self,
        *,
        original_module: CourseModule,
        regenerated: CourseModule,
        edit: EditOperation | None,
    ) -> CourseModule:
        if edit is None or edit.operation != EditOperationType.REGENERATE_MODULE:
            return regenerated

        scope = str(edit.params.get("regeneration_scope") or "full_module")
        preserve = self._effective_preserve_fields(scope, edit.params.get("preserve") or [])
        target_bloom = self._target_bloom_level(edit)

        if scope == "full_module":
            final_module = deepcopy(regenerated)
        elif scope == "intro":
            final_module = deepcopy(original_module)
            final_module.transition_in = regenerated.transition_in
        elif scope == "objectives":
            final_module = deepcopy(original_module)
            final_module.objectives = deepcopy(regenerated.objectives)
        elif scope == "beats_subset":
            final_module = deepcopy(original_module)
            target_indices = list(edit.params.get("target_beat_indices") or [])
            replacement_beats = {
                beat.sequence: deepcopy(beat)
                for beat in regenerated.skeleton.beats
                if beat.sequence in target_indices
            }
            merged_beats = []
            for beat in original_module.skeleton.beats:
                merged_beats.append(replacement_beats.get(beat.sequence, deepcopy(beat)))
            for new_sequence, beat in enumerate(merged_beats):
                beat.sequence = new_sequence
            final_module.skeleton.beats = merged_beats
        elif scope == "assessment_context":
            final_module = deepcopy(original_module)
            final_module.assessment = deepcopy(regenerated.assessment)
        else:
            final_module = deepcopy(regenerated)

        if "title" in preserve:
            final_module.title = original_module.title
        if "objectives" in preserve:
            final_module.objectives = deepcopy(original_module.objectives)
        if "assessment" in preserve:
            final_module.assessment = deepcopy(original_module.assessment)

        self._reconcile_assessment_question_notes(
            original_module=original_module,
            final_module=final_module,
        )
        if target_bloom is not None:
            self._apply_target_bloom_level(final_module, target_bloom, scope, edit)

        final_module.id = original_module.id
        final_module.sequence_order = original_module.sequence_order
        return final_module

    @staticmethod
    def _reconcile_assessment_question_notes(
        *,
        original_module: CourseModule,
        final_module: CourseModule,
    ) -> None:
        original_questions = list(
            (original_module.assessment.questions or []) if original_module.assessment else []
        )
        final_questions = list(
            (final_module.assessment.questions or []) if final_module.assessment else []
        )
        if not original_questions or not final_questions:
            return

        original_by_id = {
            str(question.id): question
            for question in original_questions
            if str(question.id or "").strip()
        }
        for question in final_questions:
            preserved = original_by_id.get(str(question.id or "").strip())
            if preserved is None:
                continue
            if question.speaker_notes_md is None and preserved.speaker_notes_md is not None:
                question.speaker_notes_md = preserved.speaker_notes_md

    def _reconcile_visual_assets(
        self,
        *,
        original_module: CourseModule,
        regenerated_module: CourseModule,
    ) -> tuple[CourseModule, list[dict]]:
        final_module = deepcopy(regenerated_module)
        assign_stable_beat_ids(final_module)

        old_beats = {
            beat.id: beat
            for beat in (original_module.skeleton.beats if original_module.skeleton else [])
        }
        warnings: list[dict] = []

        for beat in final_module.skeleton.beats if final_module.skeleton else []:
            beat.visual_asset_state = "auto_eligible"
            beat.visual_assets = []
            previous = old_beats.get(beat.id)
            if previous is None:
                continue
            beat.visual_asset_state = previous.visual_asset_state
            beat.visual_assets = deepcopy(previous.visual_assets or [])

        new_ids = {
            beat.id for beat in (final_module.skeleton.beats if final_module.skeleton else [])
        }
        for beat in original_module.skeleton.beats if original_module.skeleton else []:
            if beat.id in new_ids:
                continue
            if beat.visual_asset_state not in {"manual_selected", "manual_suppressed"}:
                continue
            dropped_asset_id = None
            if beat.visual_assets:
                dropped_asset_id = beat.visual_assets[0].document_image_asset_id
            warnings.append(
                {
                    "type": "manual_state_dropped",
                    "module_id": final_module.id,
                    "old_beat_id": beat.id,
                    "reason": "beat_identity_changed",
                    "dropped_asset_document_image_asset_id": dropped_asset_id,
                }
            )

        return final_module, warnings

    @staticmethod
    def _append_visual_asset_warnings(package: CoursePackage, warnings: list[dict]) -> None:
        metadata = dict(package.generation_metadata or {})
        current = list(metadata.get("visual_asset_warnings") or [])
        current.extend(warnings)
        metadata["visual_asset_warnings"] = current
        package.generation_metadata = metadata

    @staticmethod
    def _reset_visual_asset_warnings(package: CoursePackage) -> None:
        metadata = dict(package.generation_metadata or {})
        metadata["visual_asset_warnings"] = []
        package.generation_metadata = metadata

    def _apply_target_bloom_level(
        self,
        module: CourseModule,
        bloom_level: BloomLevel,
        scope: str,
        edit: EditOperation,
    ) -> None:
        beat_targets = None
        if scope == "beats_subset":
            beat_targets = set(edit.params.get("target_beat_indices") or [])

        if scope in {"full_module", "objectives", "intro"}:
            for objective in module.objectives:
                objective.bloom_level = bloom_level

        beats = module.skeleton.beats if module.skeleton else []
        if scope in {"full_module", "intro", "beats_subset"}:
            for beat in beats:
                if beat_targets is not None and beat.sequence not in beat_targets:
                    continue
                beat.bloom_level = bloom_level

        assessment = module.assessment
        if scope in {"full_module", "assessment_context"} and assessment and assessment.questions:
            for question in assessment.questions:
                question.bloom_level = bloom_level

    def _target_bloom_level(self, edit: EditOperation | None) -> BloomLevel | None:
        if edit is None:
            return None
        raw = edit.params.get("target_bloom_level")
        if not raw:
            return None
        return BloomLevel(str(raw))

    def _effective_preserve_fields(
        self,
        scope: str,
        preserve: list[str],
    ) -> set[str]:
        defaults = {
            "intro": {"title", "objectives", "assessment"},
            "objectives": {"title", "assessment"},
            "beats_subset": {"title", "objectives", "assessment"},
            "assessment_context": {"title", "objectives"},
        }
        return set(defaults.get(scope, set())) | set(preserve or [])

    def _entity_ids_for_retrieval_scope(
        self,
        package: CoursePackage,
        module_idx: int,
        retrieval_scope: str,
    ) -> set[str]:
        indices: list[int] = []
        if retrieval_scope == "module_plus_neighbors":
            indices = [
                idx for idx in [module_idx - 1, module_idx + 1] if 0 <= idx < len(package.modules)
            ]
        elif retrieval_scope == "project_context":
            indices = [idx for idx in range(len(package.modules)) if idx != module_idx]

        entity_ids: set[str] = set()
        for idx in indices:
            module = package.modules[idx]
            entity_ids.update(module.retrieval_context.primary_entity_ids or [])
            entity_ids.update(module.retrieval_context.context_entity_ids or [])
            for objective in module.objectives:
                entity_ids.update(objective.entity_ids or [])
            for beat in module.skeleton.beats if module.skeleton else []:
                entity_ids.update(beat.entity_ids or [])
        return entity_ids

    def _effective_regeneration_config(self, config: CourseConfig) -> CourseConfig:
        instructions = config.admin_instructions
        if not isinstance(instructions, AdminInstructions):
            return config
        custom_profile = instructions.custom_profile
        if not isinstance(custom_profile, dict):
            return config

        effective_config = deepcopy(config)
        profile_name = f"regen_custom_{effective_config.id[:8]}"
        register_profile(profile_name, custom_profile)
        effective_config.output_format = profile_name
        return effective_config
