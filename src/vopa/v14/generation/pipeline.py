"""V14 Course Generation Pipeline - Config + CKB → CoursePackage.

V15: Knowledge-first pipeline. Returns CoursePackage (no agent fields).

6-phase pipeline:
1. SCOPE RESOLUTION - Graph traversal + optional LLM selection (0-1 LLM calls)
2. MODULE CLUSTERING - Community detection + topic grouping (0 LLM calls)
3. BLUEPRINT GENERATION - Titles, objectives, arc (2-3 LLM calls or 0)
4. SKELETON GENERATION - Knowledge-first beats (1-2 per module or 0)
5. ASSESSMENT GENERATION - Questions, criteria (1-2 per module or 0)
6. PACKAGE ASSEMBLY - Final assembly + validation (1 LLM call or 0)
"""

import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.generation.admin_compiler import AdminCompiler
from vopa.v14.generation.assessment_generator import AssessmentGenerator
from vopa.v14.generation.assessment_identity import assign_stable_assessment_question_ids
from vopa.v14.generation.beat_identity import assign_stable_beat_ids
from vopa.v14.generation.blueprint_generator import BlueprintGenerator
from vopa.v14.generation.module_clusterer import ModuleClusterer
from vopa.v14.generation.output_profiles import get_profile
from vopa.v14.generation.package_assembler import PackageAssembler
from vopa.v14.generation.scope_resolver import ScopeResolver
from vopa.v14.generation.skeleton_critic import SkeletonCritic
from vopa.v14.generation.skeleton_generator import SkeletonGenerator
from vopa.v14.generation.skeleton_repairer import SkeletonRepairer
from vopa.v14.generation.skeleton_validator import QualityVerdict, SkeletonValidator
from vopa.v14.models.admin import AdminInstructions
from vopa.v14.models.blueprint import CourseBlueprint
from vopa.v14.models.config import CourseConfig
from vopa.v14.models.enums import BlueprintStatus
from vopa.v14.models.runtime import (
    ConceptMapCluster,
    ConceptMapEdge,
    ConceptMapNode,
    ConceptMapPackage,
    CoursePackage,
)

logger = logging.getLogger(__name__)


class QualityGateError(Exception):
    """Raised when quality gate blocks the package from publishing.

    Attributes:
        blocking_reasons: List of human-readable reasons.
        requires_human_review: Always True when this is raised.
        metadata: Full quality gate metadata dict.
    """

    def __init__(self, message: str, blocking_reasons: list[str], metadata: dict):
        super().__init__(message)
        self.blocking_reasons = blocking_reasons
        self.requires_human_review = True
        self.metadata = metadata


class CourseGenerationPipeline:
    """Main pipeline: CourseConfig + CKB → CoursePackage.

    V15: Returns CoursePackage (knowledge-first, no agent fields).
    Supports a blueprint checkpoint where the admin can review
    and approve the course structure before content generation.
    """

    def __init__(
        self,
        ckb: CompanyKnowledgeBase,
        llm=None,
    ) -> None:
        self.ckb = ckb
        self.llm = llm

        # Initialize phase components
        self.scope_resolver = ScopeResolver(ckb, llm=llm)
        self.admin_compiler = AdminCompiler(ckb)
        self.module_clusterer = ModuleClusterer(ckb)
        self.blueprint_generator = BlueprintGenerator(ckb, llm=llm)
        self.skeleton_generator = SkeletonGenerator(ckb, llm=llm)
        self.assessment_generator = AssessmentGenerator(ckb, llm=llm)
        self.package_assembler = PackageAssembler(ckb, llm=llm)

    @staticmethod
    def _generation_workers(total_modules: int) -> int:
        """Resolve worker count for parallel module generation."""
        raw = os.getenv("VOPA_GENERATION_WORKERS", "4").strip()
        try:
            configured = int(raw)
        except ValueError:
            configured = 4
        configured = max(1, configured)
        return min(total_modules, configured)

    def _run_indexed_parallel(
        self,
        total_items: int,
        phase_name: str,
        fn,
    ) -> list:
        """Run per-index tasks in parallel while preserving output order."""
        if total_items <= 1:
            return [fn(0)] if total_items == 1 else []

        workers = self._generation_workers(total_items)
        if workers <= 1:
            return [fn(i) for i in range(total_items)]

        logger.info(
            "%s: parallel execution enabled (%d workers, %d items)",
            phase_name,
            workers,
            total_items,
        )
        results: list = [None] * total_items
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {executor.submit(fn, i): i for i in range(total_items)}
            for future in as_completed(futures):
                idx = futures[future]
                try:
                    results[idx] = future.result()
                except Exception as exc:  # noqa: BLE001
                    raise RuntimeError(
                        f"{phase_name} failed for module index={idx}: {exc}"
                    ) from exc
        return results

    @staticmethod
    def _max_repair_iterations() -> int:
        """Resolve quality-gate repair iterations from env."""
        raw = os.getenv("VOPA_QUALITY_REPAIR_MAX_ITERATIONS", "").strip()
        if not raw:
            return CourseGenerationPipeline.MAX_REPAIR_ITERATIONS
        try:
            value = int(raw)
        except ValueError:
            return CourseGenerationPipeline.MAX_REPAIR_ITERATIONS
        return max(0, value)

    def generate_blueprint(self, config: CourseConfig) -> CourseBlueprint:
        """Generate a CourseBlueprint (phases 1-3).

        This is the checkpoint where admin can review and approve.
        Cost: 0-3 LLM calls.
        """
        # Validate config
        errors = config.validate()
        if errors:
            raise ValueError(f"Invalid CourseConfig: {errors}")

        warnings = config.get_warnings()
        if warnings:
            for w in warnings:
                logger.warning(f"Config warning: {w}")

        instructions = self._resolve_admin_instructions(config)
        if instructions and not instructions.is_empty():
            warnings = instructions.validate(self.ckb)
            for warning in warnings:
                logger.warning("Admin instructions warning: %s", warning)
            self.admin_compiler.apply_bloom_overrides(instructions)

        # Phase 1: Scope Resolution (0-1 LLM calls)
        logger.info("Phase 1: Scope Resolution")
        resolved_scope = self.scope_resolver.resolve(config)
        if instructions and not instructions.is_empty():
            resolved_scope = self.admin_compiler.apply_to_scope(instructions, resolved_scope)

        if not resolved_scope.included_entity_ids:
            raise ValueError(
                "Scope resolution produced no entities. "
                "Check that source documents contain relevant content."
            )

        # Phase 2: Module Clustering (0 LLM calls)
        logger.info("Phase 2: Module Clustering")
        clusters = self.module_clusterer.cluster(resolved_scope, config)

        if not clusters:
            raise ValueError("Module clustering produced no clusters.")

        # Phase 2b: Topic Grouping within clusters
        for cluster in clusters:
            self.module_clusterer.group_into_topics(cluster, config=config)

        # Phase 3: Blueprint Generation (2-3 LLM calls or 0)
        logger.info("Phase 3: Blueprint Generation")
        blueprint = self.blueprint_generator.generate(clusters, resolved_scope, config)
        if instructions and not instructions.is_empty():
            blueprint = self.admin_compiler.apply_to_blueprint(instructions, blueprint)

        # Store topic groups on blueprint modules for downstream use
        for i, cluster in enumerate(clusters):
            if i < len(blueprint.modules):
                blueprint.modules[i].topic_groups = cluster.topic_groups

        logger.info(
            f"Blueprint generated: {len(blueprint.modules)} modules, "
            f"~{blueprint.estimated_duration_minutes} min"
        )
        return blueprint

    def generate_package(
        self,
        config: CourseConfig,
        blueprint: CourseBlueprint,
    ) -> CoursePackage | ConceptMapPackage:
        """Generate the CoursePackage from an approved blueprint (phases 4-6).

        Call this AFTER the admin has approved the blueprint.
        Cost: 1-2 LLM calls per module (or 0 with template fallback).

        Returns ConceptMapPackage when output_format is "concept_map".
        """
        if blueprint.status == BlueprintStatus.REJECTED:
            raise ValueError("Cannot generate package from a rejected blueprint.")
        if blueprint.status != BlueprintStatus.APPROVED:
            if hasattr(blueprint, "approve"):
                blueprint.approve(by="auto")
            else:
                blueprint.status = BlueprintStatus.APPROVED

        instructions = self._resolve_admin_instructions(config)
        effective_config = config
        custom_profile_name: str | None = None
        if (
            instructions
            and instructions.custom_profile
            and isinstance(instructions.custom_profile, dict)
        ):
            from vopa.v14.generation.output_profiles import register_profile

            custom_profile_name = f"admin_custom_{config.id[:8]}"
            register_profile(custom_profile_name, instructions.custom_profile)
            effective_config = deepcopy(config)
            effective_config.output_format = custom_profile_name

        profile = get_profile(effective_config.output_format)

        try:
            phase_t0 = time.monotonic()
            # Concept map branch: graph output, skip skeleton/assessment/assembly
            if profile.get("output_type") == "graph":
                logger.info("Concept map branch: generating graph output")
                return self._generate_concept_map(blueprint, effective_config)

            total_modules = len(blueprint.modules)

            # Phase 4: Skeleton Generation (1-2 LLM calls per module)
            p4_t0 = time.monotonic()
            logger.info(f"Phase 4: Skeleton Generation ({total_modules} modules)")

            def _build_module(i: int):
                module_bp = blueprint.modules[i]
                # Pass topic groups if available
                topic_groups = getattr(module_bp, "topic_groups", None)
                return self.skeleton_generator.generate_module(
                    module_bp,
                    effective_config,
                    i,
                    total_modules,
                    topic_groups=topic_groups,
                )

            modules = self._run_indexed_parallel(
                total_items=total_modules,
                phase_name="Phase 4 Skeleton Generation",
                fn=_build_module,
            )
            logger.info("Phase 4 completed in %.1fs", time.monotonic() - p4_t0)

            # Phase 4b: Module pattern diversity
            profile_beats = set(profile.get("beat_sequence", []))
            SkeletonGenerator.diversify_module_patterns(modules, profile_beats=profile_beats)
            for module in modules:
                assign_stable_beat_ids(module)

            # Phase 5: Assessment Generation (1-2 LLM calls per module)
            p5_t0 = time.monotonic()
            if profile.get("assessment", True):
                logger.info(f"Phase 5: Assessment Generation ({total_modules} modules)")

                def _build_assessment(i: int):
                    module_bp = blueprint.modules[i]
                    return self.assessment_generator.generate(module_bp, effective_config)

                assessments = self._run_indexed_parallel(
                    total_items=total_modules,
                    phase_name="Phase 5 Assessment Generation",
                    fn=_build_assessment,
                )
                for i, assessment in enumerate(assessments):
                    modules[i].assessment = assessment
                    assign_stable_assessment_question_ids(modules[i])
                logger.info("Phase 5 completed in %.1fs", time.monotonic() - p5_t0)
            else:
                logger.info("Phase 5: Assessment skipped (output format has assessment=False)")

            # Phase 6: Package Assembly (1 LLM call or 0)
            p6_t0 = time.monotonic()
            logger.info("Phase 6: Package Assembly")
            package = self.package_assembler.assemble(modules, blueprint, effective_config)
            logger.info("Phase 6 completed in %.1fs", time.monotonic() - p6_t0)

            # Phase 7: Quality Gate + Repair Loop
            p7_t0 = time.monotonic()
            package = self._quality_gate(package)
            logger.info("Phase 7 completed in %.1fs", time.monotonic() - p7_t0)

            logger.info(
                f"Package generated: {len(package.modules)} modules, "
                f"{package.metadata.estimated_duration_minutes} min"
            )
            logger.info("generate_package total time: %.1fs", time.monotonic() - phase_t0)
            return package
        finally:
            if custom_profile_name:
                from vopa.v14.generation.output_profiles import unregister_profile

                unregister_profile(custom_profile_name)

    def _generate_concept_map(
        self,
        blueprint: CourseBlueprint,
        config: CourseConfig,
    ) -> ConceptMapPackage:
        """Generate a ConceptMapPackage from the blueprint scope."""
        included_ids = set(blueprint.resolved_scope.included_entity_ids)

        # Nodes from included entities
        nodes = []
        for eid in sorted(included_ids):
            entity = self.ckb.get_entity(eid)
            if not entity:
                continue
            # Importance: based on number of relations (degree centrality)
            degree = sum(
                1
                for r in self.ckb.relations.values()
                if r.source_entity_id == eid or r.target_entity_id == eid
            )
            total = max(len(self.ckb.relations), 1)
            importance = min(degree / total + 0.3, 1.0)

            nodes.append(
                ConceptMapNode(
                    entity_id=eid,
                    canonical_name=entity.canonical_name,
                    entity_type=entity.entity_type,
                    definition=entity.definition,
                    importance=round(importance, 2),
                )
            )

        # Edges from relations where both endpoints are in scope
        edges = []
        for relation in self.ckb.relations.values():
            if (
                relation.source_entity_id in included_ids
                and relation.target_entity_id in included_ids
            ):
                source = self.ckb.get_entity(relation.source_entity_id)
                target = self.ckb.get_entity(relation.target_entity_id)
                if source and target:
                    edges.append(
                        ConceptMapEdge(
                            from_entity=source.canonical_name,
                            to_entity=target.canonical_name,
                            relation=relation.relation_type.value,
                            label=relation.evidence_text[:80]
                            if relation.evidence_text
                            else relation.relation_type.value,
                        )
                    )

        # Clusters from blueprint modules
        clusters = []
        for module_bp in blueprint.modules:
            module_entity_ids = [eid for eid in module_bp.entity_ids if eid in included_ids]
            if module_entity_ids:
                clusters.append(
                    ConceptMapCluster(
                        name=module_bp.title,
                        entity_ids=module_entity_ids,
                    )
                )

        logger.info(
            f"Concept map: {len(nodes)} nodes, {len(edges)} edges, {len(clusters)} clusters"
        )

        return ConceptMapPackage(
            course_config_id=config.id,
            output_format="concept_map",
            nodes=nodes,
            edges=edges,
            clusters=clusters,
        )

    def generate_full(self, config: CourseConfig) -> CoursePackage | ConceptMapPackage:
        """Generate the complete package in one shot (no blueprint checkpoint).

        Convenience method for testing and automated workflows.
        Auto-approves the blueprint.
        """
        blueprint = self.generate_blueprint(config)
        if hasattr(blueprint, "approve"):
            blueprint.approve(by="auto")
        else:
            blueprint.status = BlueprintStatus.APPROVED
        return self.generate_package(config, blueprint)

    def generate(self, config: CourseConfig) -> CoursePackage | ConceptMapPackage:
        """Backward-compatible alias used by CLI/services."""
        return self.generate_full(config)

    MAX_REPAIR_ITERATIONS = 3

    def _quality_gate(self, package: CoursePackage) -> CoursePackage:
        """Run skeleton quality gate with auto-repair loop.

        - PASS: return immediately
        - REPAIR: critique → repair → re-validate, up to MAX_REPAIR_ITERATIONS
        - FAIL: raise QualityGateError

        Tracks quality_gate metadata in package.generation_metadata.
        Sets requires_human_review flag for blocked outcomes.
        """
        validator = SkeletonValidator()
        critic = SkeletonCritic()
        repairer = SkeletonRepairer()

        initial_result = validator.validate(package)
        repair_log: list[dict] = []

        logger.info(
            f"Quality gate: verdict={initial_result.verdict.value}, "
            f"score={initial_result.score.total:.1f}/100"
        )

        # Build quality_gate metadata (populated throughout)
        gate_meta = {
            "initial_score": initial_result.score.total,
            "initial_verdict": initial_result.verdict.value,
            "final_score": initial_result.score.total,
            "final_verdict": initial_result.verdict.value,
            "repair_iterations": 0,
            "actions_proposed": 0,
            "actions_applied": 0,
            "blocking_reasons": [],
            "requires_human_review": False,
        }

        # Immediate FAIL
        if initial_result.verdict == QualityVerdict.FAIL:
            blocking = [
                f"[{v.severity}] {v.code}: {v.description}"
                for v in initial_result.violations
                if v.severity in ("critical", "error")
            ]
            gate_meta["blocking_reasons"] = blocking
            gate_meta["requires_human_review"] = True
            raise QualityGateError(
                f"Skeleton quality gate FAIL (score={initial_result.score.total:.1f}). "
                f"{len(blocking)} blocking violation(s).",
                blocking_reasons=blocking,
                metadata=gate_meta,
            )

        best_package = package
        best_score = initial_result.score.total
        result = initial_result
        total_proposed = 0
        total_applied = 0

        max_repair_iterations = self._max_repair_iterations()
        for iteration in range(max_repair_iterations):
            if result.verdict == QualityVerdict.PASS:
                break

            logger.info(
                f"Repair iteration {iteration + 1}/{max_repair_iterations} "
                f"(score={result.score.total:.1f})"
            )

            critique_result = critic.critique(result, best_package)
            actions = critique_result.actions

            # Check for unfixable issues
            if critique_result.unfixable_codes:
                logger.warning(f"Unfixable violations: {critique_result.unfixable_codes}")

            if not actions:
                logger.info("No repair actions available, stopping repair loop")
                break

            total_proposed += len(actions)
            repaired, logs = repairer.repair(best_package, actions)
            applied = [log for log in logs if log.applied]
            total_applied += len(applied)

            repair_log.append(
                {
                    "iteration": iteration + 1,
                    "actions_proposed": len(actions),
                    "actions_applied": len(applied),
                    "unfixable_codes": list(critique_result.unfixable_codes),
                    "details": [log.details for log in applied],
                }
            )

            result = validator.validate(repaired)
            gate_meta["repair_iterations"] = iteration + 1

            logger.info(
                f"Post-repair: verdict={result.verdict.value}, score={result.score.total:.1f}"
            )

            if result.score.total >= best_score:
                best_package = repaired
                best_score = result.score.total
            else:
                logger.warning(
                    f"Repair iteration {iteration + 1} worsened score "
                    f"({result.score.total:.1f} < {best_score:.1f}), "
                    f"keeping best version"
                )
                break

        # Final evaluation
        final_result = validator.validate(best_package)
        gate_meta["final_score"] = final_result.score.total
        gate_meta["final_verdict"] = final_result.verdict.value
        gate_meta["actions_proposed"] = total_proposed
        gate_meta["actions_applied"] = total_applied

        # Check for placeholder content (repair artifacts)
        has_placeholders = any(v.code == "PLACEHOLDER_CONTENT" for v in final_result.violations)

        # Determine final disposition
        classified = SkeletonValidator.classify_violations(final_result.violations)
        has_blocking = len(classified["blocking"]) > 0

        if final_result.verdict == QualityVerdict.FAIL or has_blocking:
            blocking = [f"[{v.severity}] {v.code}: {v.description}" for v in classified["blocking"]]
            if not blocking:
                blocking = [
                    f"[{v.severity}] {v.code}: {v.description}"
                    for v in final_result.violations
                    if v.severity in ("critical", "error")
                ]
            gate_meta["blocking_reasons"] = blocking
            gate_meta["requires_human_review"] = True
            raise QualityGateError(
                f"Skeleton quality gate blocked after repair "
                f"(score={best_score:.1f}). "
                f"{len(blocking)} blocking reason(s).",
                blocking_reasons=blocking,
                metadata=gate_meta,
            )

        if final_result.verdict == QualityVerdict.REPAIR:
            # REPAIR verdict persists — couldn't fully fix
            blocking = [
                f"[{v.severity}] {v.code}: {v.description}"
                for v in final_result.violations
                if v.severity in ("critical", "error")
            ]
            if has_placeholders:
                blocking.append("Package contains placeholder content from auto-repair")
            gate_meta["blocking_reasons"] = blocking
            gate_meta["requires_human_review"] = True
            raise QualityGateError(
                f"Skeleton quality gate REPAIR unresolved "
                f"(score={best_score:.1f}). "
                f"Requires human review.",
                blocking_reasons=blocking,
                metadata=gate_meta,
            )

        # PASS — check placeholder safety
        if has_placeholders:
            gate_meta["requires_human_review"] = True
            gate_meta["blocking_reasons"] = [
                "Package contains placeholder content from auto-repair"
            ]
            raise QualityGateError(
                f"Skeleton quality gate PASS but contains placeholder content "
                f"(score={best_score:.1f}). Requires human review.",
                blocking_reasons=gate_meta["blocking_reasons"],
                metadata=gate_meta,
            )

        # Clean PASS
        gate_meta["requires_human_review"] = False
        if not best_package.generation_metadata:
            best_package.generation_metadata = {}
        best_package.generation_metadata["quality_gate"] = gate_meta
        if repair_log:
            best_package.generation_metadata["repair_log"] = repair_log

        return best_package

    def apply_edit_and_regenerate(
        self,
        package: CoursePackage,
        edit,
        config: CourseConfig,
    ) -> CoursePackage:
        """Apply a structured edit, analyze impact, and selectively regenerate.

        Flow:
        1. Validate edit
        2. Record in state machine (resets to DRAFT if needed)
        3. Apply edit to package
        4. Analyze impact
        5. Scoped regeneration (or full fallback)
        6. Re-run quality gate

        Returns the updated CoursePackage.
        Raises QualityGateError if quality gate fails after regeneration.
        """
        from vopa.v14.generation.edit_operations import EditOperationApplier
        from vopa.v14.generation.impact_graph import ImpactAnalyzer
        from vopa.v14.generation.review_state_machine import ReviewStateMachine
        from vopa.v14.generation.selective_regenerator import (
            ScopedRegenerationError,
            SelectiveRegenerator,
        )

        # 1. Validate
        errors = edit.validate()
        if errors:
            raise ValueError(f"Invalid edit: {'; '.join(errors)}")

        # 2. State machine
        state_machine = ReviewStateMachine(package)
        original_package = deepcopy(package)

        # 3. Apply edit
        applier = EditOperationApplier()
        before, after = applier.apply(package, edit)
        state_machine.apply_edit(edit, before, after)

        # 4. Impact analysis
        analyzer = ImpactAnalyzer()
        impact = analyzer.analyze(package, edit)

        # Store impact log
        if not package.generation_metadata:
            package.generation_metadata = {}
        package.generation_metadata.setdefault("impact_log", [])
        package.generation_metadata["impact_log"].append(
            {
                "operation": edit.operation.value,
                "impacted_modules": impact.impacted_modules,
                "impacted_objectives": impact.impacted_objectives,
                "impacted_beats": impact.impacted_beats,
                "safe_to_regenerate_scoped": impact.safe_to_regenerate_scoped,
            }
        )

        # 5. Selective regeneration
        regenerator = SelectiveRegenerator(self.ckb, llm=self.llm)

        try:
            if impact.safe_to_regenerate_scoped:
                package = regenerator.regenerate_scoped(
                    package,
                    impact,
                    config,
                    edit=edit,
                    original_package=original_package,
                )
            else:
                package = regenerator.regenerate_full(
                    package,
                    config,
                    edit=edit,
                    original_package=original_package,
                )
        except ScopedRegenerationError as exc:
            logger.warning(f"Scoped regen failed, falling back to full: {exc}")
            package = regenerator.regenerate_full(
                package,
                config,
                edit=edit,
                original_package=original_package,
            )

        # 6. Quality gate
        package = self._quality_gate(package)

        return package

    @staticmethod
    def _resolve_admin_instructions(
        config: CourseConfig,
    ) -> AdminInstructions | None:
        raw = config.admin_instructions
        if isinstance(raw, AdminInstructions):
            return raw
        if isinstance(raw, dict):
            return AdminInstructions.from_dict(raw)
        if isinstance(raw, str):
            return AdminInstructions(notes=raw)
        return None
