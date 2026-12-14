"""VoiceRenderer — transforms CoursePackage → VoiceRuntimePackage.

Takes a pure-knowledge CoursePackage and a VoiceDeliveryConfig, producing a
VoiceRuntimePackage with agent directives, interaction branching, system/module
prompts, and pacing hints.

LLM usage: 1 system prompt + 1 per module + 1 per beat (or 0 with template fallback).
"""

import logging

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.llm.protocol import LLMProviderProtocol
from vopa.v14.models.enums import BeatType, InteractionAction
from vopa.v14.models.runtime import Beat, CourseModule, CoursePackage
from vopa.v14.models.voice import (
    BeatInteraction,
    EvaluationCriteria,
    IncorrectBranch,
    InteractionBranch,
    PartialBranch,
    VoiceBeat,
    VoiceDeliveryConfig,
    VoiceModule,
    VoiceRuntimePackage,
)
from vopa.v14.prompts import prompt_manager

logger = logging.getLogger(__name__)


class VoiceRenderer:
    """Transforms a CoursePackage into a VoiceRuntimePackage.

    Pattern: LLM-enhanced rendering with template fallback.
    """

    def __init__(
        self,
        ckb: CompanyKnowledgeBase,
        llm: LLMProviderProtocol | None = None,
    ) -> None:
        self.ckb = ckb
        self.llm = llm

    def render(
        self,
        package: CoursePackage,
        voice_config: VoiceDeliveryConfig,
    ) -> VoiceRuntimePackage:
        """Render a CoursePackage into a VoiceRuntimePackage."""
        system_prompt = self._generate_system_prompt(package, voice_config)

        voice_modules = []
        for module in package.modules:
            voice_module = self._render_module(module, voice_config)
            voice_modules.append(voice_module)

        return VoiceRuntimePackage(
            source_package_id=package.id,
            voice_config=voice_config,
            agent_system_prompt=system_prompt,
            modules=voice_modules,
        )

    # ── System Prompt ────────────────────────────────────────────

    def _generate_system_prompt(
        self,
        package: CoursePackage,
        voice_config: VoiceDeliveryConfig,
    ) -> str:
        if self.llm:
            try:
                return self._generate_system_prompt_llm(package, voice_config)
            except Exception:
                logger.warning("LLM system prompt failed, using template")

        return self._generate_system_prompt_template(package, voice_config)

    def _generate_system_prompt_llm(
        self,
        package: CoursePackage,
        voice_config: VoiceDeliveryConfig,
    ) -> str:
        module_list = "\n".join(f"- {m.title}" for m in package.modules)
        persona_part = f"\nPersona: {voice_config.agent_name}" + (
            f" - {voice_config.persona_description}" if voice_config.persona_description else ""
        )
        department_part = ""
        assumed_knowledge_part = ""
        if package.learner_context.assumed_knowledge:
            assumed_knowledge_part = "Conoscenze pregresse: " + ", ".join(
                package.learner_context.assumed_knowledge
            )

        system_prompt = prompt_manager.get("voice_rendering", "system_prompt_llm_system")
        user_prompt = prompt_manager.render(
            "voice_rendering",
            "system_prompt_llm_user",
            title=package.metadata.title,
            audience_role=package.learner_context.role,
            audience_seniority=package.learner_context.seniority.value,
            department_part=department_part,
            tone=voice_config.pacing,
            interaction_level=voice_config.interaction_level,
            flexibility="balanced",
            persona_part=persona_part,
            module_list=module_list,
            assumed_knowledge_part=assumed_knowledge_part,
        )

        result = self.llm.generate(system_prompt, user_prompt, max_tokens=2000)
        if result and len(result) > 50:
            return result
        return self._generate_system_prompt_template(package, voice_config)

    def _generate_system_prompt_template(
        self,
        package: CoursePackage,
        voice_config: VoiceDeliveryConfig,
    ) -> str:
        tone_key = (
            f"tone_{voice_config.pacing}"
            if voice_config.pacing in ("friendly", "professional", "coaching", "formal")
            else "tone_professional"
        )
        try:
            tone_instruction = prompt_manager.get("voice_rendering", tone_key)
        except KeyError:
            tone_instruction = prompt_manager.get("voice_rendering", "tone_professional")

        interaction_key = f"interaction_{voice_config.interaction_level}"
        try:
            interaction_instruction = prompt_manager.get("voice_rendering", interaction_key)
        except KeyError:
            interaction_instruction = prompt_manager.get("voice_rendering", "interaction_medium")

        persona_part = f", nome {voice_config.agent_name}" if voice_config.agent_name else ""
        department_part = ""

        return prompt_manager.render(
            "voice_rendering",
            "system_prompt_template",
            title=package.metadata.title,
            persona_part=persona_part,
            audience_role=package.learner_context.role,
            department_part=department_part,
            audience_seniority=package.learner_context.seniority.value,
            tone_instruction=tone_instruction,
            interaction_instruction=interaction_instruction,
        )

    # ── Module Rendering ─────────────────────────────────────────

    def _render_module(
        self,
        module: CourseModule,
        voice_config: VoiceDeliveryConfig,
    ) -> VoiceModule:
        module_prompt = self._generate_module_prompt(module, voice_config)

        voice_beats = []
        for beat in module.skeleton.beats:
            voice_beat = self._render_beat(beat, voice_config)
            voice_beats.append(voice_beat)

        return VoiceModule(
            source_module_id=module.id,
            module_prompt=module_prompt,
            voice_beats=voice_beats,
        )

    def _generate_module_prompt(
        self,
        module: CourseModule,
        voice_config: VoiceDeliveryConfig,
    ) -> str:
        if self.llm:
            try:
                return self._generate_module_prompt_llm(module, voice_config)
            except Exception:
                logger.warning(f"LLM module prompt failed for {module.title}, using template")

        return self._generate_module_prompt_template(module, voice_config)

    def _generate_module_prompt_llm(
        self,
        module: CourseModule,
        voice_config: VoiceDeliveryConfig,
    ) -> str:
        objectives_text = (
            "\n".join(f"- {obj.statement}" for obj in module.objectives)
            or "Nessun obiettivo specificato."
        )

        entity_names = []
        for eid in module.retrieval_context.primary_entity_ids:
            entity = self.ckb.get_entity(eid)
            if entity:
                entity_names.append(entity.canonical_name)
        concepts_text = ", ".join(entity_names) or "Concetti del modulo"

        chunk_snippets = []
        for cid in module.retrieval_context.primary_chunk_ids[:3]:
            chunk = self.ckb.get_chunk(cid)
            if chunk:
                chunk_snippets.append(chunk.text[:200])
        chunk_text = "\n---\n".join(chunk_snippets) or "Nessun estratto disponibile."

        system_prompt = prompt_manager.get("voice_rendering", "module_prompt_system")
        user_prompt = prompt_manager.render(
            "voice_rendering",
            "module_prompt_user",
            title=module.title,
            audience_role="learner",
            audience_seniority="mid",
            learning_context="Formazione",
            objectives_text=objectives_text,
            concepts_text=concepts_text,
            chunk_snippets=chunk_text,
            tone=voice_config.pacing,
            interaction_level=voice_config.interaction_level,
            flexibility="balanced",
        )

        result = self.llm.generate(system_prompt, user_prompt, max_tokens=1000)
        if result and len(result) > 30:
            return result
        return self._generate_module_prompt_template(module, voice_config)

    def _generate_module_prompt_template(
        self,
        module: CourseModule,
        voice_config: VoiceDeliveryConfig,
    ) -> str:
        objectives_text = (
            "\n".join(f"- {obj.statement}" for obj in module.objectives)
            or "Nessun obiettivo specificato."
        )

        entity_names = []
        for eid in module.retrieval_context.primary_entity_ids:
            entity = self.ckb.get_entity(eid)
            if entity:
                entity_names.append(entity.canonical_name)
        concepts_text = ", ".join(entity_names) or "Concetti del modulo"

        return prompt_manager.render(
            "voice_rendering",
            "module_prompt_template",
            title=module.title,
            audience_role="learner",
            audience_seniority="mid",
            learning_context="Formazione",
            objectives_text=objectives_text,
            concepts_text=concepts_text,
            tone=voice_config.pacing,
            interaction_level=voice_config.interaction_level,
            flexibility="balanced",
        )

    # ── Beat Rendering ───────────────────────────────────────────

    def _render_beat(
        self,
        beat: Beat,
        voice_config: VoiceDeliveryConfig,
    ) -> VoiceBeat:
        directive = self._content_to_directive(beat, voice_config)

        interaction = None
        if beat.type in (BeatType.CHECK, BeatType.PRACTICE):
            interaction = self._generate_interaction(beat, voice_config)

        pacing = {
            "duration_seconds": beat.estimated_duration_seconds,
            "pause_after": True,
        }

        return VoiceBeat(
            source_beat_id=beat.id,
            agent_directive=directive,
            pacing=pacing,
            interaction=interaction,
        )

    def _content_to_directive(
        self,
        beat: Beat,
        voice_config: VoiceDeliveryConfig,
    ) -> str:
        if self.llm:
            try:
                return self._content_to_directive_llm(beat, voice_config)
            except Exception:
                logger.warning(f"LLM directive failed for beat {beat.id}, using template")

        return self._content_to_directive_template(beat, voice_config)

    def _content_to_directive_llm(
        self,
        beat: Beat,
        voice_config: VoiceDeliveryConfig,
    ) -> str:
        content_text = self._beat_content_text(beat)

        system_prompt = prompt_manager.get("voice_rendering", "directive_system")
        user_prompt = prompt_manager.render(
            "voice_rendering",
            "directive_user",
            beat_type=beat.type.value,
            topic=beat.topic,
            content_text=content_text,
            tone=voice_config.pacing,
            interaction_level=voice_config.interaction_level,
        )

        result = self.llm.generate(system_prompt, user_prompt, max_tokens=300)
        if result and len(result) > 10:
            return result
        return self._content_to_directive_template(beat, voice_config)

    def _content_to_directive_template(
        self,
        beat: Beat,
        voice_config: VoiceDeliveryConfig,
    ) -> str:
        if beat.type == BeatType.TEACH:
            points = " ".join(cp.point for cp in beat.content_points if cp.point)
            return f"Spiega: {points}" if points else f"Spiega: {beat.topic}"

        if beat.type == BeatType.CHECK:
            return f"Fai questa domanda: {beat.question or beat.topic}"

        if beat.type == BeatType.PRACTICE:
            scenario = beat.scenario or ""
            task = beat.task or ""
            return f"Proponi scenario: {scenario} {task}".strip()

        # HOOK, EXAMPLE, RECAP, BRIDGE
        points = " ".join(cp.point for cp in beat.content_points if cp.point)
        label = beat.type.value.upper()
        return f"[{label}]: {points}" if points else f"[{label}]: {beat.topic}"

    def _beat_content_text(self, beat: Beat) -> str:
        """Extract text content from a beat for LLM prompts."""
        if beat.content_points:
            return "\n".join(f"- {cp.point}" for cp in beat.content_points if cp.point)
        if beat.question:
            return f"Domanda: {beat.question}"
        if beat.scenario:
            return f"Scenario: {beat.scenario}\nCompito: {beat.task or ''}"
        return beat.topic

    # ── Interaction Generation ───────────────────────────────────

    def _generate_interaction(
        self,
        beat: Beat,
        voice_config: VoiceDeliveryConfig,
    ) -> BeatInteraction:
        if self.llm:
            try:
                return self._generate_interaction_llm(beat, voice_config)
            except Exception:
                logger.warning(f"LLM interaction failed for beat {beat.id}, using template")

        return self._generate_interaction_template(beat, voice_config)

    def _generate_interaction_llm(
        self,
        beat: Beat,
        voice_config: VoiceDeliveryConfig,
    ) -> BeatInteraction:
        prompt_text = beat.question or beat.scenario or beat.topic
        expected_answer = beat.expected_answer or ""
        wrong_patterns = ""
        if beat.wrong_answer_patterns:
            wrong_patterns = ", ".join(
                str(p.get("pattern", "")) for p in beat.wrong_answer_patterns
            )

        system_prompt = prompt_manager.get("voice_rendering", "interaction_system")
        user_prompt = prompt_manager.render(
            "voice_rendering",
            "interaction_user",
            beat_type=beat.type.value,
            prompt_text=prompt_text,
            expected_answer=expected_answer,
            wrong_patterns=wrong_patterns,
            tone=voice_config.pacing,
        )

        result = self.llm.generate_json(system_prompt, user_prompt, max_tokens=500)
        if isinstance(result, dict) and "evaluation_criteria" in result:
            ec = result["evaluation_criteria"]
            return BeatInteraction(
                prompt=prompt_text,
                evaluation_criteria=EvaluationCriteria(
                    must_mention=ec.get("must_mention", []),
                    should_mention=ec.get("should_mention", []),
                    red_flags=ec.get("red_flags", []),
                ),
                on_correct=InteractionBranch(
                    action=InteractionAction.PRAISE_AND_NEXT,
                    message_hint=result.get("on_correct", {}).get("message", ""),
                ),
                on_partial=PartialBranch(
                    action=InteractionAction.HINT,
                    message_hint=result.get("on_partial", {}).get("message", ""),
                    missing_points=result.get("on_partial", {}).get("missing_points", []),
                ),
                on_incorrect=IncorrectBranch(
                    action=InteractionAction.RETEACH,
                    message_hint=result.get("on_incorrect", {}).get("message", ""),
                ),
            )

        return self._generate_interaction_template(beat, voice_config)

    def _generate_interaction_template(
        self,
        beat: Beat,
        voice_config: VoiceDeliveryConfig,
    ) -> BeatInteraction:
        prompt_text = beat.question or beat.scenario or beat.topic

        # Build evaluation criteria from beat data
        must_mention = []
        if beat.expected_answer:
            must_mention.append(beat.expected_answer)

        red_flags = []
        if beat.wrong_answer_patterns:
            for p in beat.wrong_answer_patterns:
                if isinstance(p, dict) and p.get("pattern"):
                    red_flags.append(str(p["pattern"]))

        # Select branch messages based on beat type
        if beat.type == BeatType.CHECK:
            on_correct_msg = prompt_manager.get("voice_rendering", "on_correct_praise")
            on_partial_msg = prompt_manager.get("voice_rendering", "on_partial_hint")
            on_incorrect_msg = prompt_manager.get("voice_rendering", "on_incorrect_reteach")
        else:  # PRACTICE
            on_correct_msg = prompt_manager.get("voice_rendering", "on_correct_practice")
            on_partial_msg = prompt_manager.get("voice_rendering", "on_partial_practice")
            on_incorrect_msg = prompt_manager.get("voice_rendering", "on_incorrect_practice")

        return BeatInteraction(
            prompt=prompt_text,
            evaluation_criteria=EvaluationCriteria(
                must_mention=must_mention,
                red_flags=red_flags,
            ),
            on_correct=InteractionBranch(
                action=InteractionAction.PRAISE_AND_NEXT,
                message_hint=on_correct_msg,
            ),
            on_partial=PartialBranch(
                action=InteractionAction.HINT,
                message_hint=on_partial_msg,
            ),
            on_incorrect=IncorrectBranch(
                action=InteractionAction.RETEACH,
                message_hint=on_incorrect_msg,
            ),
        )
