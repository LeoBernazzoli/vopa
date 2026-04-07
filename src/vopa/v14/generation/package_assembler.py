"""Phase 6: Package Assembly - Assembles the final CoursePackage.

V15: No agent/voice/delivery fields. Pure knowledge output with
generation_metadata for traceability.
"""

import logging
from datetime import datetime
from typing import Optional

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.llm.protocol import LLMProviderProtocol
from vopa.v14.models.config import CourseConfig
from vopa.v14.models.blueprint import CourseBlueprint
from vopa.v14.models.runtime import (
    BeatType,
    ContentPoint,
    CourseClosing,
    CourseModule,
    CourseOpening,
    CoursePackage,
    LearnerContext,
    RuntimeMetadata,
)
from vopa.v14.models.ckb import GlossaryEntry
from vopa.v14.models.enums import BloomLevel, HookType
from vopa.v14.prompts import prompt_manager

logger = logging.getLogger(__name__)


class PackageAssembler:
    """Assembles the final CoursePackage (knowledge-first, no agent fields).

    Steps:
    1. Assemble CoursePackage
    2. Extract glossary subset from CKB
    3. Generate course opening/closing
    4. Build generation_metadata (stats)
    5. Validate content integrity
    6. Calculate final duration estimates

    LLM calls: 1-2 (or 0 with template fallback).
    """

    def __init__(
        self,
        ckb: CompanyKnowledgeBase,
        llm: Optional[LLMProviderProtocol] = None,
    ) -> None:
        self.ckb = ckb
        self.llm = llm

    def assemble(
        self,
        modules: list[CourseModule],
        blueprint: CourseBlueprint,
        config: CourseConfig,
    ) -> CoursePackage:
        """Assemble the complete course package."""
        # Gather all entity IDs from modules for glossary
        all_entity_ids: set[str] = set()
        for module in modules:
            all_entity_ids.update(module.retrieval_context.primary_entity_ids)
            all_entity_ids.update(module.retrieval_context.context_entity_ids)

        # Extract glossary
        glossary = self.ckb.get_glossary_subset(sorted(all_entity_ids))

        # Generate opening/closing
        opening = self._generate_opening(blueprint, config)
        closing = self._generate_closing(modules, config)

        # Calculate total duration
        total_duration = sum(m.estimated_duration_minutes for m in modules)

        # Metadata
        metadata = RuntimeMetadata(
            title=config.title,
            language=config.language,
            estimated_duration_minutes=total_duration,
            total_modules=len(modules),
            difficulty=config.structure.difficulty,
        )

        # Learner context
        learner_context = LearnerContext(
            role=config.audience.role,
            seniority=config.audience.seniority,
            assumed_knowledge=config.audience.assumed_knowledge,
            learning_context=config.audience.learning_context,
        )

        # Build generation metadata
        generation_metadata = self._build_generation_metadata(modules, config)

        package = CoursePackage(
            course_config_id=config.id,
            blueprint_id=blueprint.id,
            metadata=metadata,
            learner_context=learner_context,
            output_format=config.output_format,
            admin_instructions=config.admin_instructions,
            generation_metadata=generation_metadata,
            glossary=glossary,
            course_opening=opening,
            course_closing=closing,
            modules=modules,
        )

        # Validate
        issues = self._validate(package)
        if issues:
            logger.warning(f"Package validation issues: {issues}")

        logger.info(
            f"Package assembled: {len(modules)} modules, "
            f"{total_duration} min, {len(glossary)} glossary entries"
        )
        return package

    def _build_generation_metadata(
        self, modules: list[CourseModule], config: CourseConfig
    ) -> dict:
        """Build statistics about the generation run."""
        total_beats = 0
        bloom_counts: dict[str, int] = {}
        total_content_points = 0
        total_entities: set[str] = set()

        for module in modules:
            for beat in module.skeleton.beats:
                total_beats += 1
                bloom_val = beat.bloom_level.value if hasattr(beat.bloom_level, 'value') else str(beat.bloom_level)
                bloom_counts[bloom_val] = bloom_counts.get(bloom_val, 0) + 1
                total_content_points += len(beat.content_points)
                total_entities.update(beat.entity_ids)

        return {
            "generated_at": datetime.utcnow().isoformat(),
            "output_format": config.output_format,
            "total_modules": len(modules),
            "total_beats": total_beats,
            "total_content_points": total_content_points,
            "total_entities": len(total_entities),
            "bloom_distribution": bloom_counts,
        }

    def _generate_opening(
        self, blueprint: CourseBlueprint, config: CourseConfig
    ) -> CourseOpening:
        """Generate course opening."""
        if self.llm:
            try:
                return self._generate_opening_llm(blueprint, config)
            except Exception:
                logger.warning("LLM opening failed, using template")

        return self._generate_opening_template(blueprint, config)

    def _generate_opening_llm(
        self, blueprint: CourseBlueprint, config: CourseConfig
    ) -> CourseOpening:
        """Generate course opening using LLM."""
        module_titles = [m.title for m in blueprint.modules]
        system_prompt = prompt_manager.get("package", "opening_system")
        user_prompt = prompt_manager.render(
            "package", "opening_user",
            title=config.title,
            audience_role=config.audience.role,
            audience_seniority=config.audience.seniority.value,
            modules=", ".join(module_titles),
            duration=blueprint.estimated_duration_minutes,
            opening_hook=blueprint.course_arc.opening_hook,
            language=config.language,
        )

        result = self.llm.generate_json(system_prompt, user_prompt, max_tokens=500)
        if isinstance(result, dict) and result.get("hook"):
            return CourseOpening(
                hook_type=HookType.SCENARIO,
                hook_content=str(result.get("hook", blueprint.course_arc.opening_hook)),
                course_overview=str(result.get("overview", "")),
                estimated_time_announcement=str(result.get("time_announcement", "")),
            )
        return self._generate_opening_template(blueprint, config)

    def _generate_opening_template(
        self, blueprint: CourseBlueprint, config: CourseConfig
    ) -> CourseOpening:
        """Generate course opening using templates (fallback)."""
        module_titles = [m.title for m in blueprint.modules]
        overview = (
            f"In questo corso vedremo {len(module_titles)} argomenti: "
            f"{', '.join(module_titles)}."
        )

        total_duration = blueprint.estimated_duration_minutes
        time_announcement = f"Ci vorranno circa {total_duration} minuti."

        return CourseOpening(
            hook_type=HookType.SCENARIO,
            hook_content=blueprint.course_arc.opening_hook,
            course_overview=overview,
            estimated_time_announcement=time_announcement,
        )

    def _generate_closing(
        self, modules: list[CourseModule], config: CourseConfig
    ) -> CourseClosing:
        """Generate course closing."""
        if self.llm:
            try:
                return self._generate_closing_llm(modules, config)
            except Exception:
                logger.warning("LLM closing failed, using template")

        return self._generate_closing_template(modules, config)

    def _generate_closing_llm(
        self, modules: list[CourseModule], config: CourseConfig
    ) -> CourseClosing:
        """Generate course closing using LLM."""
        module_summaries = []
        for m in modules[:5]:
            obj_text = m.objectives[0].statement if m.objectives else m.title
            module_summaries.append(f"- {m.title}: {obj_text}")

        system_prompt = prompt_manager.get("package", "closing_system")
        user_prompt = prompt_manager.render(
            "package", "closing_user",
            title=config.title,
            audience_role=config.audience.role,
            audience_seniority=config.audience.seniority.value,
            module_summaries="\n".join(module_summaries),
            language=config.language,
        )

        result = self.llm.generate_json(system_prompt, user_prompt, max_tokens=500)
        if isinstance(result, dict):
            summary = result.get("summary_points", [])
            if isinstance(summary, str):
                summary = [summary]
            if summary:
                return CourseClosing(
                    summary_points=[str(s) for s in summary[:5]],
                    closing_message=str(result.get("closing_message", "")),
                    next_steps=str(result.get("next_steps", "")),
                )
        return self._generate_closing_template(modules, config)

    def _generate_closing_template(
        self, modules: list[CourseModule], config: CourseConfig
    ) -> CourseClosing:
        """Generate course closing using templates (fallback)."""
        summary_points = []
        for module in modules:
            if module.objectives:
                summary_points.append(module.objectives[0].statement)

        return CourseClosing(
            summary_points=summary_points[:5],
            closing_message=prompt_manager.render(
                "package", "closing_message_template",
                title=config.title, audience_role=config.audience.role,
            ),
            next_steps=prompt_manager.get("package", "closing_next_steps_default"),
        )

    def _validate(self, package: CoursePackage) -> list[str]:
        """Validate package integrity (V15: content-based, no agent fields)."""
        issues: list[str] = []

        if not package.modules:
            issues.append("No modules in package")

        for module in package.modules:
            if not module.skeleton.beats:
                issues.append(f"Module {module.id} has no beats")
            if not module.objectives:
                issues.append(f"Module {module.id} has no objectives")

            # Validate TEACH beats have content_points
            for beat in module.skeleton.beats:
                if beat.type == BeatType.TEACH and not beat.content_points:
                    issues.append(
                        f"Module {module.id}: TEACH beat {beat.id} has no content_points"
                    )

            # Validate entity/chunk refs exist in CKB
            for eid in module.retrieval_context.primary_entity_ids:
                if not self.ckb.get_entity(eid):
                    issues.append(f"Entity {eid} not found in CKB")

            for cid in module.retrieval_context.primary_chunk_ids:
                if not self.ckb.get_chunk(cid):
                    issues.append(f"Chunk {cid} not found in CKB")

        return issues
