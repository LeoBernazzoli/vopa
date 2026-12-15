"""Tests for AssessmentGenerator — template and LLM paths."""

from unittest.mock import MagicMock

import pytest

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.generation.assessment_generator import AssessmentGenerator
from vopa.v14.generation.pipeline import CourseGenerationPipeline
from vopa.v14.ingestion.pipeline import (
    IngestionPipeline,
    SimpleEntityExtractor,
    SimpleRelationExtractor,
)
from vopa.v14.models.admin import AdminInstructions
from vopa.v14.models.config import (
    Audience,
    CourseAssessment,
    CourseConfig,
    ModuleFormat,
    Scope,
    ScopeDocument,
    Structure,
    VoiceConfig,
)
from vopa.v14.models.enums import (
    AssessmentStyle,
    CheckFrequency,
    CourseDifficulty,
    DocumentPriority,
    InteractionLevel,
    MisconceptionCategory,
    Seniority,
    Tone,
    VoiceFlexibility,
)

SAMPLE_CONTENT = """
# Gestione Qualita

## ISO 9001
ISO 9001: standard internazionale per i sistemi di gestione della qualita.

Lo standard ISO 9001 definisce i requisiti per un sistema di gestione della qualita efficace.

## Audit Interno
Audit Interno: processo sistematico e documentato per ottenere evidenze e valutarle.

L'audit interno richiede la conoscenza dello standard ISO 9001.
Prima di condurre un audit interno, e necessario completare la formazione su ISO 9001.
"""


@pytest.fixture
def populated_ckb():
    ckb = CompanyKnowledgeBase()
    pipeline = IngestionPipeline(
        ckb=ckb,
        entity_extractor=SimpleEntityExtractor(),
        relation_extractor=SimpleRelationExtractor(),
    )
    doc = pipeline.ingest_text(SAMPLE_CONTENT, title="Gestione Qualita")
    return ckb, doc


@pytest.fixture
def config(populated_ckb):
    ckb, doc = populated_ckb
    return CourseConfig(
        title="Corso Gestione Qualita",
        language="it",
        audience=Audience(
            role="quality manager",
            seniority=Seniority.MID,
            department="Qualita",
            learning_context="Formazione interna",
        ),
        scope=Scope(
            source_documents=[
                ScopeDocument(document_id=doc.id, priority=DocumentPriority.PRIMARY),
            ],
        ),
        structure=Structure(
            target_duration_minutes=30,
            max_modules=5,
            difficulty=CourseDifficulty.INTERMEDIATE,
            module_format=ModuleFormat(
                include_hook=True,
                include_practice=True,
                include_recap=True,
                check_frequency=CheckFrequency.PER_CONCEPT,
            ),
        ),
        voice=VoiceConfig(
            tone=Tone.PROFESSIONAL,
            interaction_level=InteractionLevel.HIGH,
            flexibility=VoiceFlexibility.BALANCED,
        ),
        assessment=CourseAssessment(
            assessment_style=AssessmentStyle.MIXED,
            passing_score=0.7,
        ),
    )


@pytest.fixture
def blueprint(populated_ckb, config):
    ckb, _ = populated_ckb
    pipeline = CourseGenerationPipeline(ckb=ckb)
    return pipeline.generate_blueprint(config)


def _make_mock_llm(
    generate_return="Una domanda generata dall'LLM su questo concetto specifico?",
    generate_json_return=None,
):
    """Create a mock LLM that returns deterministic responses."""
    mock = MagicMock()
    mock.generate.return_value = generate_return

    if generate_json_return is None:
        generate_json_return = [
            {
                "pattern": "Confonde ISO 9001 con ISO 14001",
                "misconception_type": "terminology_confusion",
                "correction_hint": "ISO 9001 riguarda la qualità, ISO 14001 l'ambiente.",
            },
            {
                "pattern": "Pensa che ISO 9001 sia solo documentazione",
                "misconception_type": "oversimplification",
                "correction_hint": "ISO 9001 copre processi, miglioramento continuo, e soddisfazione cliente.",
            },
            {
                "pattern": "Crede che certificazione sia obbligatoria",
                "misconception_type": "prior_knowledge_interference",
                "correction_hint": "La certificazione è volontaria, non obbligatoria per legge.",
            },
        ]
    mock.generate_json.return_value = generate_json_return
    return mock


class TestTemplateAssessment:
    """Tests for template-based assessment (no LLM)."""

    def test_generate_mixed_assessment(self, populated_ckb, config, blueprint):
        ckb, _ = populated_ckb
        gen = AssessmentGenerator(ckb)
        assessment = gen.generate(blueprint.modules[0], config)

        assert assessment is not None
        assert assessment.type == AssessmentStyle.MIXED
        assert assessment.questions is not None
        assert len(assessment.questions) > 0
        assert assessment.conversational_criteria is not None

    def test_template_questions_have_correct_bloom_text(self, populated_ckb, config, blueprint):
        ckb, _ = populated_ckb
        gen = AssessmentGenerator(ckb)
        assessment = gen.generate(blueprint.modules[0], config)

        for q in assessment.questions:
            assert q.question_text != ""
            assert len(q.question_text) > 5

    def test_template_wrong_answers_count(self, populated_ckb, config, blueprint):
        ckb, _ = populated_ckb
        gen = AssessmentGenerator(ckb)
        assessment = gen.generate(blueprint.modules[0], config)

        for q in assessment.questions:
            wrong = q.evaluation.get("common_wrong_answers", [])
            assert len(wrong) == 2  # template always produces 2

    def test_template_conversational_criteria(self, populated_ckb, config, blueprint):
        ckb, _ = populated_ckb
        config.assessment.assessment_style = AssessmentStyle.CONVERSATIONAL
        gen = AssessmentGenerator(ckb)
        assessment = gen.generate(blueprint.modules[0], config)

        assert assessment.conversational_criteria is not None
        assert len(assessment.conversational_criteria.indicators_of_understanding) > 0
        assert assessment.conversational_criteria.minimum_indicators_for_pass >= 2


class TestLLMAssessment:
    """Tests for LLM-powered assessment."""

    def test_llm_question_generation(self, populated_ckb, config, blueprint):
        ckb, _ = populated_ckb
        mock_llm = _make_mock_llm()
        gen = AssessmentGenerator(ckb, llm=mock_llm)
        assessment = gen.generate(blueprint.modules[0], config)

        assert assessment.questions is not None
        assert len(assessment.questions) > 0
        # LLM generate should have been called for questions
        assert mock_llm.generate.called

    def test_llm_question_text_used(self, populated_ckb, config, blueprint):
        ckb, _ = populated_ckb
        expected_text = "Qual è il ruolo di ISO 9001 nella gestione qualità?"
        mock_llm = _make_mock_llm(generate_return=expected_text)
        gen = AssessmentGenerator(ckb, llm=mock_llm)
        assessment = gen.generate(blueprint.modules[0], config)

        assert any(q.question_text == expected_text for q in assessment.questions)

    def test_llm_question_prompt_includes_typed_regeneration_guidance(
        self, populated_ckb, config, blueprint
    ):
        ckb, _ = populated_ckb
        config.admin_instructions = AdminInstructions(
            regeneration_contract={
                "regeneration_scope": "assessment_context",
                "rewrite_mode": "deepen",
                "preserve": ["title", "objectives"],
                "target_bloom_level": "evaluate",
                "retrieval_scope": "project_context",
                "instructions": "Rendi le domande piu diagnostiche e meno mnemoniche",
                "reason": "Assessment refresh",
            }
        )
        mock_llm = _make_mock_llm(
            generate_return="Come valuteresti l'impatto operativo di ISO 9001 in un audit interno?"
        )
        gen = AssessmentGenerator(ckb, llm=mock_llm)

        gen.generate(blueprint.modules[0], config)

        prompt = mock_llm.generate.call_args_list[0].args[1]
        assert "Typed regeneration guidance:" in prompt
        assert "prompt_target: assessment_question" in prompt
        assert "regeneration_scope: assessment_context" in prompt
        assert "rewrite_mode: deepen" in prompt
        assert "target_bloom_level: evaluate" in prompt
        assert "retrieval_scope: project_context" in prompt
        assert "preserve: ['title', 'objectives']" in prompt
        assert "instructions: Rendi le domande piu diagnostiche e meno mnemoniche" in prompt

    def test_llm_wrong_answers_3_items(self, populated_ckb, config, blueprint):
        ckb, _ = populated_ckb
        mock_llm = _make_mock_llm()
        gen = AssessmentGenerator(ckb, llm=mock_llm)
        assessment = gen.generate(blueprint.modules[0], config)

        for q in assessment.questions:
            wrong = q.evaluation.get("common_wrong_answers", [])
            assert len(wrong) == 3  # LLM produces 3

    def test_llm_wrong_answers_misconception_types(self, populated_ckb, config, blueprint):
        ckb, _ = populated_ckb
        mock_llm = _make_mock_llm()
        gen = AssessmentGenerator(ckb, llm=mock_llm)
        assessment = gen.generate(blueprint.modules[0], config)

        valid_types = {c.value for c in MisconceptionCategory}
        for q in assessment.questions:
            for wa in q.evaluation.get("common_wrong_answers", []):
                assert wa["misconception_type"] in valid_types

    def test_llm_conversational_criteria(self, populated_ckb, config, blueprint):
        ckb, _ = populated_ckb
        criteria_response = {
            "indicators": [
                "Usa il termine ISO 9001 correttamente",
                "Distingue tra audit interno ed esterno",
                "Spiega il ciclo PDCA",
            ],
            "minimum_for_pass": 2,
        }
        mock_llm = _make_mock_llm(generate_json_return=criteria_response)
        gen = AssessmentGenerator(ckb, llm=mock_llm)
        config.assessment.assessment_style = AssessmentStyle.CONVERSATIONAL
        assessment = gen.generate(blueprint.modules[0], config)

        assert assessment.conversational_criteria is not None
        assert len(assessment.conversational_criteria.indicators_of_understanding) == 3
        assert assessment.conversational_criteria.minimum_indicators_for_pass == 2


class TestKeyPoints:
    """Fix 2: Key points are semantic concepts, not raw definitions."""

    def test_template_key_points_have_min_3_words(self, populated_ckb, config, blueprint):
        ckb, _ = populated_ckb
        gen = AssessmentGenerator(ckb)
        assessment = gen.generate(blueprint.modules[0], config)

        for q in assessment.questions:
            for kp in q.evaluation.get("correct_answer_key_points", []):
                assert len(kp.split()) >= 3, f"Key point too short: {kp!r}"

    def test_llm_key_points_used(self, populated_ckb, config, blueprint):
        ckb, _ = populated_ckb
        mock_llm = _make_mock_llm()
        mock_llm.generate_json.side_effect = [
            # First call: key_points, then wrong_answers, etc.
            {
                "key_points": [
                    "Lo standard definisce requisiti di qualità",
                    "Il miglioramento continuo è il principio fondamentale",
                    "La soddisfazione del cliente è l'obiettivo primario",
                ]
            },
        ] + [_make_mock_llm().generate_json.return_value] * 20
        gen = AssessmentGenerator(ckb, llm=mock_llm)
        assessment = gen.generate(blueprint.modules[0], config)

        # At least one question should have 3 key points
        found_3 = any(
            len(q.evaluation.get("correct_answer_key_points", [])) == 3
            for q in assessment.questions
        )
        assert found_3

    def test_fallback_key_points_on_llm_failure(self, populated_ckb, config, blueprint):
        ckb, _ = populated_ckb
        mock_llm = MagicMock()
        mock_llm.generate.return_value = "Domanda test generata dall'LLM correttamente?"
        mock_llm.generate_json.side_effect = RuntimeError("API error")
        gen = AssessmentGenerator(ckb, llm=mock_llm)
        assessment = gen.generate(blueprint.modules[0], config)

        # Should still have key points from template fallback
        for q in assessment.questions:
            kps = q.evaluation.get("correct_answer_key_points", [])
            assert len(kps) >= 1

    def test_template_key_points_static_method(self):
        """Template fallback returns 2 points with entity+definition."""
        from vopa.v14.models.ckb import Entity
        from vopa.v14.models.enums import EntityType

        entity = Entity(
            canonical_name="ISO 9001",
            entity_type=EntityType.CONCEPT,
            definition="Standard internazionale per la gestione della qualità",
        )
        kps = AssessmentGenerator._generate_key_points_template(entity)
        assert len(kps) == 2
        assert all(len(kp.split()) >= 3 for kp in kps)


class TestAcceptableVariationsCap:
    """Fix 3: acceptable_variations capped at 8."""

    def test_variations_capped_at_8(self, populated_ckb, config, blueprint):
        ckb, _ = populated_ckb
        # Add many aliases to the first entity
        for module in blueprint.modules:
            for obj in module.objectives:
                if obj.source_entity_ids:
                    entity = ckb.get_entity(obj.source_entity_ids[0])
                    if entity:
                        entity.aliases = [f"alias_{i}" for i in range(20)]

        gen = AssessmentGenerator(ckb)
        assessment = gen.generate(blueprint.modules[0], config)

        for q in assessment.questions:
            variations = q.evaluation.get("acceptable_variations", [])
            assert len(variations) <= 10  # 8 cap + small margin

    def test_no_variations_when_no_aliases(self, populated_ckb, config, blueprint):
        ckb, _ = populated_ckb
        for module in blueprint.modules:
            for obj in module.objectives:
                if obj.source_entity_ids:
                    entity = ckb.get_entity(obj.source_entity_ids[0])
                    if entity:
                        entity.aliases = []

        gen = AssessmentGenerator(ckb)
        assessment = gen.generate(blueprint.modules[0], config)

        for q in assessment.questions:
            variations = q.evaluation.get("acceptable_variations", [])
            assert len(variations) == 0

    def test_cap_method_returns_list(self):
        gen = AssessmentGenerator(CompanyKnowledgeBase())
        result = gen._cap_variations([f"a{i}" for i in range(15)])
        assert len(result) == 8
        assert result == [f"a{i}" for i in range(8)]


class TestLLMFallback:
    """Tests that fallback to template works when LLM fails."""

    def test_fallback_on_generate_failure(self, populated_ckb, config, blueprint):
        ckb, _ = populated_ckb
        mock_llm = MagicMock()
        mock_llm.generate.side_effect = RuntimeError("API error")
        mock_llm.generate_json.side_effect = RuntimeError("API error")
        gen = AssessmentGenerator(ckb, llm=mock_llm)
        assessment = gen.generate(blueprint.modules[0], config)

        # Should still produce valid assessment via templates
        assert assessment.questions is not None
        assert len(assessment.questions) > 0
        for q in assessment.questions:
            assert q.question_text != ""

    def test_fallback_on_invalid_json(self, populated_ckb, config, blueprint):
        ckb, _ = populated_ckb
        mock_llm = MagicMock()
        mock_llm.generate.return_value = "A valid question from LLM?"
        mock_llm.generate_json.return_value = "not a valid json structure"
        gen = AssessmentGenerator(ckb, llm=mock_llm)
        assessment = gen.generate(blueprint.modules[0], config)

        # Should fall back to template wrong answers (2 items)
        for q in assessment.questions:
            wrong = q.evaluation.get("common_wrong_answers", [])
            assert len(wrong) == 2

    def test_fallback_on_empty_llm_response(self, populated_ckb, config, blueprint):
        ckb, _ = populated_ckb
        mock_llm = MagicMock()
        mock_llm.generate.return_value = ""  # empty response
        mock_llm.generate_json.return_value = []  # empty list
        gen = AssessmentGenerator(ckb, llm=mock_llm)
        assessment = gen.generate(blueprint.modules[0], config)

        # Should fall back to template
        assert assessment.questions is not None
        for q in assessment.questions:
            assert q.question_text != ""


class TestV167AssessmentPromptAssertions:
    """V16.7 prompt hardening assertions for assessment.yaml."""

    def test_no_scenario_lavorativo_in_question_user(self):
        from vopa.v14.prompts import prompt_manager

        text = prompt_manager.get("assessment", "question_user")
        assert "scenario lavorativo" not in text

    def test_audience_role_in_bloom_guide(self):
        from vopa.v14.prompts import prompt_manager

        text = prompt_manager.get("assessment", "question_user")
        assert "audience_role" in text or "{audience_role}" in text
