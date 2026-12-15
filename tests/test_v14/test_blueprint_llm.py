"""Tests for LLM-enhanced BlueprintGenerator."""

from unittest.mock import MagicMock

import pytest

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.generation.blueprint_generator import BlueprintGenerator
from vopa.v14.generation.module_clusterer import ModuleClusterer
from vopa.v14.generation.scope_resolver import ScopeResolver
from vopa.v14.ingestion.pipeline import (
    IngestionPipeline,
    SimpleEntityExtractor,
    SimpleRelationExtractor,
)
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
    BlueprintStatus,
    CheckFrequency,
    CourseDifficulty,
    DocumentPriority,
    InteractionLevel,
    Seniority,
    Tone,
    VoiceFlexibility,
)

SAMPLE_CONTENT = """
# Gestione Qualita

## ISO 9001
ISO 9001: standard internazionale per i sistemi di gestione della qualita.

## Audit Interno
Audit Interno: processo sistematico per valutare conformita.

L'audit richiede conoscenza dello standard ISO 9001.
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
        title="Corso Qualita",
        language="it",
        audience=Audience(role="quality manager", seniority=Seniority.MID),
        scope=Scope(
            source_documents=[ScopeDocument(document_id=doc.id, priority=DocumentPriority.PRIMARY)],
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
        assessment=CourseAssessment(assessment_style=AssessmentStyle.MIXED, passing_score=0.7),
    )


class MockLLMProvider:
    """Mock LLM that returns structured responses."""

    def generate(
        self, system_prompt: str, user_prompt: str, max_tokens: int = 4096, temperature: float = 0.3
    ) -> str:
        if "titolo" in system_prompt.lower() or "titolo" in user_prompt.lower():
            return "Verificare la Qualità: dall'Audit alla Conformità"
        if "arco narrativo" in system_prompt.lower() or "arco narrativo" in user_prompt.lower():
            return "Il tuo primo giorno come quality manager | Padroneggiare ISO 9001 e audit | Ora sei pronto"
        return "Generated response"

    def generate_json(
        self, system_prompt: str, user_prompt: str, max_tokens: int = 4096, temperature: float = 0.1
    ) -> dict:
        return {
            "items": [
                {
                    "statement": "Pianificare un audit interno secondo ISO 9001",
                    "entity_id_index": 0,
                },
                {"statement": "Valutare la conformità di un processo", "entity_id_index": 1},
            ]
        }


class TestBlueprintWithLLM:
    def test_generates_blueprint_with_llm(self, populated_ckb, config):
        ckb, _ = populated_ckb
        resolver = ScopeResolver(ckb)
        scope = resolver.resolve(config)
        clusterer = ModuleClusterer(ckb)
        clusters = clusterer.cluster(scope, config)

        generator = BlueprintGenerator(ckb, llm=MockLLMProvider())
        blueprint = generator.generate(clusters, scope, config)

        assert len(blueprint.modules) > 0
        assert blueprint.status == BlueprintStatus.DRAFT

    def test_llm_generates_course_arc(self, populated_ckb, config):
        ckb, _ = populated_ckb
        resolver = ScopeResolver(ckb)
        scope = resolver.resolve(config)
        clusterer = ModuleClusterer(ckb)
        clusters = clusterer.cluster(scope, config)

        generator = BlueprintGenerator(ckb, llm=MockLLMProvider())
        blueprint = generator.generate(clusters, scope, config)

        assert (
            "quality manager" in blueprint.course_arc.opening_hook.lower()
            or blueprint.course_arc.opening_hook != ""
        )
        assert blueprint.course_arc.course_goal != ""
        assert blueprint.course_arc.closing_message != ""

    def test_llm_generates_objectives(self, populated_ckb, config):
        ckb, _ = populated_ckb
        resolver = ScopeResolver(ckb)
        scope = resolver.resolve(config)
        clusterer = ModuleClusterer(ckb)
        clusters = clusterer.cluster(scope, config)

        generator = BlueprintGenerator(ckb, llm=MockLLMProvider())
        blueprint = generator.generate(clusters, scope, config)

        for module in blueprint.modules:
            assert len(module.objectives) > 0
            for obj in module.objectives:
                assert obj.statement != ""


class TestBlueprintBackwardCompat:
    def test_works_without_llm(self, populated_ckb, config):
        ckb, _ = populated_ckb
        resolver = ScopeResolver(ckb)
        scope = resolver.resolve(config)
        clusterer = ModuleClusterer(ckb)
        clusters = clusterer.cluster(scope, config)

        generator = BlueprintGenerator(ckb)  # No LLM
        blueprint = generator.generate(clusters, scope, config)

        assert len(blueprint.modules) > 0
        assert blueprint.course_arc is not None

    def test_llm_error_falls_back_to_template(self, populated_ckb, config):
        ckb, _ = populated_ckb
        resolver = ScopeResolver(ckb)
        scope = resolver.resolve(config)
        clusterer = ModuleClusterer(ckb)
        clusters = clusterer.cluster(scope, config)

        # LLM that always fails
        failing_llm = MagicMock()
        failing_llm.generate.side_effect = Exception("API Error")
        failing_llm.generate_json.side_effect = Exception("API Error")

        generator = BlueprintGenerator(ckb, llm=failing_llm)
        blueprint = generator.generate(clusters, scope, config)

        # Should still work via template fallback
        assert len(blueprint.modules) > 0
        assert blueprint.course_arc is not None


class TestTitleSanitization:
    """Fix 7: Module titles must not contain markdown formatting."""

    def test_sanitize_strips_bold_markdown(self):
        assert (
            BlueprintGenerator._sanitize_title("**La Cultura Carolingia**")
            == "La Cultura Carolingia"
        )

    def test_sanitize_strips_heading_markdown(self):
        assert BlueprintGenerator._sanitize_title("## Modulo Uno") == "Modulo Uno"

    def test_sanitize_strips_italic_underscores(self):
        assert BlueprintGenerator._sanitize_title("_Igiene Alimentare_") == "Igiene Alimentare"

    def test_sanitize_strips_backticks(self):
        assert BlueprintGenerator._sanitize_title("`codice`") == "codice"

    def test_sanitize_strips_surrounding_quotes(self):
        assert BlueprintGenerator._sanitize_title('"Titolo Bello"') == "Titolo Bello"

    def test_sanitize_preserves_clean_title(self):
        assert BlueprintGenerator._sanitize_title("Sicurezza sul Lavoro") == "Sicurezza sul Lavoro"

    def test_llm_title_is_sanitized(self, populated_ckb, config):
        ckb, _ = populated_ckb
        resolver = ScopeResolver(ckb)
        scope = resolver.resolve(config)
        clusterer = ModuleClusterer(ckb)
        clusters = clusterer.cluster(scope, config)

        # LLM returns markdown-formatted title
        md_llm = MagicMock()
        md_llm.generate.return_value = "**La Qualità Totale**"
        md_llm.generate_json.return_value = {
            "items": [
                {"statement": "Obiettivo test", "entity_id_index": 0},
            ]
        }
        generator = BlueprintGenerator(ckb, llm=md_llm)
        blueprint = generator.generate(clusters, scope, config)

        for module in blueprint.modules:
            assert "*" not in module.title
            assert "#" not in module.title
            assert "_" not in module.title
            assert "`" not in module.title


class TestV167BlueprintPromptAssertions:
    """V16.7 prompt hardening assertions for blueprint.yaml."""

    def test_objectives_prompt_contains_count_guidance(self):
        from vopa.v14.prompts import prompt_manager

        text = prompt_manager.get("blueprint", "objectives_user")
        assert "3-5" in text
