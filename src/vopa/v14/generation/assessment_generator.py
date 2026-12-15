"""Phase 5: Assessment Generation - Creates assessment for each module.

V15: Generates questions, conversational criteria, wrong answer patterns.
Key_points are full sentences (>=3 words). Misconception categories are
diversified across the module. Assessment can be skipped via output profile.
"""

import logging

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.generation.regeneration_prompting import append_regeneration_prompt_brief
from vopa.v14.llm.protocol import LLMProviderProtocol
from vopa.v14.models.blueprint import ModuleBlueprint, ObjectiveBlueprint
from vopa.v14.models.config import CourseConfig
from vopa.v14.models.enums import (
    AssessmentStyle,
    BloomLevel,
    MisconceptionCategory,
)
from vopa.v14.models.runtime import (
    AssessmentQuestion,
    ConversationalCriteria,
    ModuleAssessment,
    WrongAnswer,
)
from vopa.v14.prompts import prompt_manager

logger = logging.getLogger(__name__)


class AssessmentGenerator:
    """Generates module assessments.

    LLM calls: 1-2 per module (or 0 with template fallback).
    Token output: ~800 per module.
    """

    def __init__(
        self,
        ckb: CompanyKnowledgeBase,
        llm: LLMProviderProtocol | None = None,
    ) -> None:
        self.ckb = ckb
        self.llm = llm

    def generate(
        self,
        module_blueprint: ModuleBlueprint,
        config: CourseConfig,
    ) -> ModuleAssessment:
        """Generate assessment for a module."""
        style = config.assessment.assessment_style
        passing_score = config.assessment.passing_score

        questions = None
        conversational_criteria = None

        if style in (AssessmentStyle.QUIZ, AssessmentStyle.MIXED):
            questions = self._generate_questions(module_blueprint, config)

        if style in (AssessmentStyle.CONVERSATIONAL, AssessmentStyle.MIXED):
            conversational_criteria = self._generate_conversational_criteria(
                module_blueprint, config
            )

        return ModuleAssessment(
            type=style,
            passing_score=passing_score,
            questions=questions,
            conversational_criteria=conversational_criteria,
        )

    def _generate_questions(
        self,
        blueprint: ModuleBlueprint,
        config: CourseConfig,
    ) -> list[AssessmentQuestion]:
        """Generate assessment questions for the module."""
        questions: list[AssessmentQuestion] = []

        for obj in blueprint.objectives:
            entity = None
            if obj.source_entity_ids:
                entity = self.ckb.get_entity(obj.source_entity_ids[0])

            chunks = []
            if obj.source_chunk_ids:
                for cid in obj.source_chunk_ids[:1]:
                    chunk = self.ckb.get_chunk(cid)
                    if chunk:
                        chunks.append(chunk)

            # Generate question based on Bloom level
            question_text = self._bloom_question(obj, entity, chunks, config)

            # Generate wrong answers
            wrong_answers = self._generate_wrong_answers(obj, entity, question_text, config)

            # Key points for correct answer (semantic concepts, >=3 words each)
            key_points = self._generate_key_points(entity, question_text, obj.bloom_level, config)

            question = AssessmentQuestion(
                bloom_level=obj.bloom_level,
                objective_id=obj.id,
                question_text=question_text,
                evaluation={
                    "correct_answer_key_points": key_points,
                    "acceptable_variations": self._cap_variations(entity.aliases if entity else []),
                    "common_wrong_answers": [
                        {
                            "pattern": wa.pattern,
                            "misconception_type": wa.misconception_type.value,
                            "correction_hint": wa.correction_hint,
                        }
                        for wa in wrong_answers
                    ],
                },
                source_chunk_id=chunks[0].id if chunks else "",
                source_citation=chunks[0].content[:200] if chunks else "",
            )
            questions.append(question)

        return questions

    MAX_ACCEPTABLE_VARIATIONS = 8

    def _cap_variations(self, aliases: list[str]) -> list[str]:
        """Cap acceptable_variations to MAX_ACCEPTABLE_VARIATIONS."""
        if len(aliases) > self.MAX_ACCEPTABLE_VARIATIONS:
            logger.warning(
                "Truncating %d aliases to %d", len(aliases), self.MAX_ACCEPTABLE_VARIATIONS
            )
        return list(aliases)[: self.MAX_ACCEPTABLE_VARIATIONS]

    def _generate_key_points(
        self,
        entity: object | None,
        question_text: str,
        bloom_level: BloomLevel,
        config: CourseConfig,
    ) -> list[str]:
        """Generate semantic key points for the correct answer.

        Uses LLM if available, falls back to template.
        """
        if self.llm and entity and hasattr(entity, "canonical_name"):
            try:
                return self._generate_key_points_llm(entity, question_text, bloom_level, config)
            except Exception:
                logger.warning("LLM key points failed, using template")

        return self._generate_key_points_template(entity)

    def _generate_key_points_llm(
        self,
        entity: object,
        question_text: str,
        bloom_level: BloomLevel,
        config: CourseConfig,
    ) -> list[str]:
        """Generate key points using LLM."""
        system_prompt = prompt_manager.get("assessment", "key_points_system")
        user_prompt = prompt_manager.render(
            "assessment",
            "key_points_user",
            entity_name=entity.canonical_name,
            entity_definition=getattr(entity, "definition", "") or "",
            question_text=question_text,
            bloom_level=bloom_level.value,
            audience_role=config.audience.role,
        )
        user_prompt = append_regeneration_prompt_brief(
            user_prompt,
            config,
            prompt_target="assessment_key_points",
        )
        result = self.llm.generate_json(system_prompt, user_prompt, max_tokens=500)
        items = result.get("key_points", result) if isinstance(result, dict) else result
        if not isinstance(items, list) or not items:
            raise ValueError("No key points from LLM")

        # Filter: each key point must be >= 3 words
        key_points = [str(kp) for kp in items if len(str(kp).split()) >= 3]
        if not key_points:
            raise ValueError("All key points too short")
        return key_points[:5]

    @staticmethod
    def _generate_key_points_template(entity: object | None) -> list[str]:
        """Generate key points using template (fallback)."""
        key_points = []
        if entity and hasattr(entity, "canonical_name"):
            key_points.append(f"Il concetto di {entity.canonical_name}")
            if hasattr(entity, "definition") and entity.definition:
                defn = entity.definition.strip()
                if len(defn.split()) >= 3:
                    key_points.append(defn)
                else:
                    key_points.append(f"{entity.canonical_name}: {defn}")
        return key_points

    def _bloom_question(
        self,
        objective: ObjectiveBlueprint,
        entity: object | None,
        chunks: list,
        config: CourseConfig,
    ) -> str:
        """Generate a question appropriate for the Bloom level.

        Uses LLM if available, falls back to template.
        """
        name = (
            entity.canonical_name
            if entity and hasattr(entity, "canonical_name")
            else "questo concetto"
        )

        # Try LLM path
        if self.llm and entity and hasattr(entity, "canonical_name"):
            try:
                return self._bloom_question_llm(objective, entity, chunks, config)
            except Exception:
                logger.warning("LLM question generation failed, using template")

        # Template fallback
        bloom_key_map = {
            BloomLevel.REMEMBER: "bloom_remember",
            BloomLevel.UNDERSTAND: "bloom_understand",
            BloomLevel.APPLY: "bloom_apply",
            BloomLevel.ANALYZE: "bloom_analyze",
            BloomLevel.EVALUATE: "bloom_evaluate",
            BloomLevel.CREATE: "bloom_create",
        }

        key = bloom_key_map.get(objective.bloom_level, "bloom_default")
        return prompt_manager.render("assessment", key, name=name)

    def _bloom_question_llm(
        self,
        objective: ObjectiveBlueprint,
        entity: object,
        chunks: list,
        config: CourseConfig,
    ) -> str:
        """Generate question using LLM."""
        chunk_context = ""
        if chunks:
            chunk_context = chunks[0].content[:300]

        entity_type = ""
        if hasattr(entity, "entity_type"):
            entity_type = (
                entity.entity_type.value
                if hasattr(entity.entity_type, "value")
                else str(entity.entity_type)
            )

        system_prompt = prompt_manager.get("assessment", "question_system")
        user_prompt = prompt_manager.render(
            "assessment",
            "question_user",
            bloom_level=objective.bloom_level.value,
            objective=objective.statement,
            entity_name=entity.canonical_name,
            entity_definition=getattr(entity, "definition", "") or "",
            entity_type=entity_type,
            audience_role=config.audience.role,
            audience_seniority=config.audience.seniority.value,
            chunk_context=chunk_context,
        )
        user_prompt = append_regeneration_prompt_brief(
            user_prompt,
            config,
            prompt_target="assessment_question",
        )

        result = self.llm.generate(system_prompt, user_prompt, max_tokens=300)
        if result and len(result.strip()) > 10:
            return result.strip()
        raise ValueError("LLM returned insufficient question text")

    # Misconception categories for rotation in template fallback.
    MISCONCEPTION_ROTATION = [
        MisconceptionCategory.TERMINOLOGY_CONFUSION,
        MisconceptionCategory.OVERSIMPLIFICATION,
        MisconceptionCategory.PRIOR_KNOWLEDGE_INTERFERENCE,
    ]

    _misconception_counter: int = 0

    def _generate_wrong_answers(
        self,
        objective: ObjectiveBlueprint,
        entity: object | None,
        question_text: str,
        config: CourseConfig,
    ) -> list[WrongAnswer]:
        """Generate common wrong answer patterns.

        Uses LLM if available, falls back to template with diversified categories.
        """
        name = (
            entity.canonical_name if entity and hasattr(entity, "canonical_name") else "il concetto"
        )

        # Try LLM path
        if self.llm and entity and hasattr(entity, "canonical_name"):
            try:
                return self._generate_wrong_answers_llm(entity, question_text, config)
            except Exception:
                logger.warning("LLM wrong answers generation failed, using template")

        # Template fallback with diversified categories
        wrong_answers: list[WrongAnswer] = []

        # Rotate through misconception categories
        cat1 = self.MISCONCEPTION_ROTATION[
            self._misconception_counter % len(self.MISCONCEPTION_ROTATION)
        ]
        self._misconception_counter += 1
        cat2 = self.MISCONCEPTION_ROTATION[
            self._misconception_counter % len(self.MISCONCEPTION_ROTATION)
        ]
        self._misconception_counter += 1

        wrong_answers.append(
            WrongAnswer(
                pattern=prompt_manager.render("assessment", "wrong_terminology_pattern", name=name),
                misconception_type=cat1,
                correction_hint=prompt_manager.render(
                    "assessment", "wrong_terminology_hint", name=name
                ),
            )
        )

        wrong_answers.append(
            WrongAnswer(
                pattern=prompt_manager.render(
                    "assessment", "wrong_oversimplification_pattern", name=name
                ),
                misconception_type=cat2,
                correction_hint=prompt_manager.render(
                    "assessment", "wrong_oversimplification_hint", name=name
                ),
            )
        )

        return wrong_answers

    def _generate_wrong_answers_llm(
        self,
        entity: object,
        question_text: str,
        config: CourseConfig,
    ) -> list[WrongAnswer]:
        """Generate wrong answers using LLM."""
        entity_type = ""
        if hasattr(entity, "entity_type"):
            entity_type = (
                entity.entity_type.value
                if hasattr(entity.entity_type, "value")
                else str(entity.entity_type)
            )

        system_prompt = prompt_manager.get("assessment", "wrong_answers_system")
        user_prompt = prompt_manager.render(
            "assessment",
            "wrong_answers_user",
            question_text=question_text,
            entity_name=entity.canonical_name,
            entity_definition=getattr(entity, "definition", "") or "",
            entity_type=entity_type,
            audience_role=config.audience.role,
            audience_seniority=config.audience.seniority.value,
        )
        user_prompt = append_regeneration_prompt_brief(
            user_prompt,
            config,
            prompt_target="assessment_wrong_answers",
        )

        result = self.llm.generate_json(system_prompt, user_prompt, max_tokens=800)

        # Parse result - expect a list of dicts
        items = (
            result
            if isinstance(result, list)
            else result.get("items", [])
            if isinstance(result, dict)
            else []
        )
        if not isinstance(items, list) or not items:
            raise ValueError("LLM returned no wrong answer items")

        valid_categories = {c.value for c in MisconceptionCategory}
        wrong_answers: list[WrongAnswer] = []

        for item in items[:3]:
            if not isinstance(item, dict):
                continue

            cat_str = item.get("misconception_type", "terminology_confusion")
            if cat_str not in valid_categories:
                cat_str = "terminology_confusion"

            wrong_answers.append(
                WrongAnswer(
                    pattern=str(item.get("pattern", "")),
                    misconception_type=MisconceptionCategory(cat_str),
                    correction_hint=str(item.get("correction_hint", "")),
                )
            )

        if not wrong_answers:
            raise ValueError("No valid wrong answers parsed from LLM response")

        return wrong_answers

    def _generate_conversational_criteria(
        self,
        blueprint: ModuleBlueprint,
        config: CourseConfig,
    ) -> ConversationalCriteria:
        """Generate criteria for conversational assessment.

        Uses LLM if available, falls back to template.
        """
        # Try LLM path
        if self.llm:
            try:
                return self._generate_conversational_criteria_llm(blueprint, config)
            except Exception:
                logger.warning("LLM conversational criteria failed, using template")

        # Template fallback
        return self._generate_conversational_criteria_template(blueprint)

    def _generate_conversational_criteria_llm(
        self,
        blueprint: ModuleBlueprint,
        config: CourseConfig,
    ) -> ConversationalCriteria:
        """Generate conversational criteria using LLM."""
        objectives_text = "\n".join(f"- {obj.statement}" for obj in blueprint.objectives)

        entities_parts = []
        for obj in blueprint.objectives:
            if obj.source_entity_ids:
                entity = self.ckb.get_entity(obj.source_entity_ids[0])
                if entity:
                    defn = entity.definition[:100] if entity.definition else "N/A"
                    entities_parts.append(f"- {entity.canonical_name}: {defn}")
        entities_text = "\n".join(entities_parts) if entities_parts else "N/A"

        system_prompt = prompt_manager.get("assessment", "criteria_system")
        user_prompt = prompt_manager.render(
            "assessment",
            "criteria_user",
            objectives_text=objectives_text,
            entities_text=entities_text,
            audience_role=config.audience.role,
            audience_seniority=config.audience.seniority.value,
        )
        user_prompt = append_regeneration_prompt_brief(
            user_prompt,
            config,
            prompt_target="assessment_criteria",
        )

        result = self.llm.generate_json(system_prompt, user_prompt, max_tokens=500)
        if not isinstance(result, dict):
            raise ValueError("LLM returned non-dict for criteria")

        indicators = result.get("indicators", [])
        if not isinstance(indicators, list) or not indicators:
            raise ValueError("No indicators in LLM response")

        minimum = result.get("minimum_for_pass", max(2, len(indicators) // 2))
        if not isinstance(minimum, int):
            minimum = max(2, len(indicators) // 2)

        return ConversationalCriteria(
            indicators_of_understanding=[str(i) for i in indicators],
            minimum_indicators_for_pass=minimum,
        )

    def _generate_conversational_criteria_template(
        self,
        blueprint: ModuleBlueprint,
    ) -> ConversationalCriteria:
        """Generate criteria using templates (fallback)."""
        indicators: list[str] = []

        for obj in blueprint.objectives:
            entity = None
            if obj.source_entity_ids:
                entity = self.ckb.get_entity(obj.source_entity_ids[0])

            if entity:
                name = entity.canonical_name
                indicators.append(
                    prompt_manager.render("assessment", "criteria_uses_term", name=name)
                )
                if entity.definition:
                    indicators.append(
                        prompt_manager.render("assessment", "criteria_demonstrates", name=name)
                    )

        # Minimum indicators based on module size
        min_indicators = max(2, len(indicators) // 2)

        return ConversationalCriteria(
            indicators_of_understanding=indicators,
            minimum_indicators_for_pass=min_indicators,
        )
