"""Tests for LLM-enhanced PackageAssembler."""

from unittest.mock import MagicMock

import pytest

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.generation.package_assembler import PackageAssembler
from vopa.v14.generation.pipeline import CourseGenerationPipeline
from vopa.v14.generation.skeleton_generator import SkeletonGenerator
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


@pytest.fixture
def modules_and_blueprint(populated_ckb, config):
    ckb, _ = populated_ckb
    pipeline = CourseGenerationPipeline(ckb=ckb)
    blueprint = pipeline.generate_blueprint(config)
    blueprint.status = BlueprintStatus.APPROVED

    gen = SkeletonGenerator(ckb)
    modules = []
    for i, mbp in enumerate(blueprint.modules):
        module = gen.generate_module(mbp, config, i, len(blueprint.modules))
        modules.append(module)

    return modules, blueprint


class MockPackageLLM:
    """Mock LLM for package assembler tests (V15 knowledge-first architecture)."""

    def generate(
        self, system_prompt: str, user_prompt: str, max_tokens: int = 4096, temperature: float = 0.3
    ) -> str:
        return "Generated response"

    def generate_json(
        self, system_prompt: str, user_prompt: str, max_tokens: int = 4096, temperature: float = 0.1
    ) -> dict:
        if "apertura" in system_prompt.lower() or "opening" in system_prompt.lower():
            return {
                "hook": "Immagina: sei al tuo primo audit interno.",
                "overview": "In questo corso imparerai a padroneggiare ISO 9001 e l'audit interno.",
                "time_announcement": "Ti servira circa mezz'ora. Pronti?",
            }
        if "chiusura" in system_prompt.lower() or "closing" in system_prompt.lower():
            return {
                "summary_points": [
                    "ISO 9001 come framework per la gestione qualita",
                    "L'audit interno come strumento di miglioramento continuo",
                ],
                "closing_message": "Ora hai gli strumenti per condurre un audit interno con competenza.",
                "next_steps": "Scarica la checklist audit dal portale aziendale.",
            }
        return {}


class TestPackageWithLLM:
    def test_llm_generates_metadata(self, populated_ckb, config, modules_and_blueprint):
        ckb, _ = populated_ckb
        modules, blueprint = modules_and_blueprint

        assembler = PackageAssembler(ckb, llm=MockPackageLLM())
        package = assembler.assemble(modules, blueprint, config)

        # V15: no agent_system_prompt, check generation_metadata instead
        assert isinstance(package.generation_metadata, dict)
        assert package.output_format != ""

    def test_llm_generates_opening(self, populated_ckb, config, modules_and_blueprint):
        ckb, _ = populated_ckb
        modules, blueprint = modules_and_blueprint

        assembler = PackageAssembler(ckb, llm=MockPackageLLM())
        package = assembler.assemble(modules, blueprint, config)

        assert package.course_opening is not None
        assert package.course_opening.hook_content != ""
        assert package.course_opening.course_overview != ""

    def test_llm_generates_closing(self, populated_ckb, config, modules_and_blueprint):
        ckb, _ = populated_ckb
        modules, blueprint = modules_and_blueprint

        assembler = PackageAssembler(ckb, llm=MockPackageLLM())
        package = assembler.assemble(modules, blueprint, config)

        assert package.course_closing is not None
        assert len(package.course_closing.summary_points) > 0
        assert package.course_closing.closing_message != ""
        assert package.course_closing.next_steps != ""

    def test_package_still_validates(self, populated_ckb, config, modules_and_blueprint):
        ckb, _ = populated_ckb
        modules, blueprint = modules_and_blueprint

        assembler = PackageAssembler(ckb, llm=MockPackageLLM())
        package = assembler.assemble(modules, blueprint, config)

        assert len(package.modules) > 0
        assert len(package.glossary) > 0
        assert package.metadata.title == config.title


class TestPackageBackwardCompat:
    def test_works_without_llm(self, populated_ckb, config, modules_and_blueprint):
        ckb, _ = populated_ckb
        modules, blueprint = modules_and_blueprint

        assembler = PackageAssembler(ckb)  # No LLM
        package = assembler.assemble(modules, blueprint, config)

        # V15: check output_format instead of agent_system_prompt
        assert package.output_format != ""
        assert package.course_opening is not None
        assert package.course_closing is not None

    def test_llm_error_falls_back(self, populated_ckb, config, modules_and_blueprint):
        ckb, _ = populated_ckb
        modules, blueprint = modules_and_blueprint

        failing_llm = MagicMock()
        failing_llm.generate.side_effect = Exception("API Error")
        failing_llm.generate_json.side_effect = Exception("API Error")

        assembler = PackageAssembler(ckb, llm=failing_llm)
        package = assembler.assemble(modules, blueprint, config)

        # Should still work via template fallback
        assert package.output_format != ""
        assert package.course_opening is not None
        assert package.course_closing is not None
        assert len(package.modules) > 0
