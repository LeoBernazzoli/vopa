"""Tests for LLM-enhanced SkeletonGenerator."""

from unittest.mock import MagicMock

import pytest

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.generation.pipeline import CourseGenerationPipeline
from vopa.v14.generation.skeleton_generator import SkeletonGenerator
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
    BeatType,
    CheckFrequency,
    CourseDifficulty,
    DocumentPriority,
    InteractionLevel,
    Seniority,
    Tone,
    VoiceFlexibility,
)

SAMPLE_CONTENT = """
# Sicurezza sul Lavoro

## DPI
DPI (Dispositivi di Protezione Individuale): equipaggiamento indossato dal lavoratore
per proteggersi da rischi residui.

I DPI devono essere conformi alla normativa EN.

## Valutazione dei Rischi
Valutazione dei Rischi: processo di identificazione e analisi dei pericoli presenti
nell'ambiente di lavoro.

La valutazione dei rischi e propedeutica alla scelta dei DPI.

## Piano di Emergenza
Piano di Emergenza: documento che descrive le procedure da seguire in caso di emergenza.
"""


@pytest.fixture
def populated_ckb():
    ckb = CompanyKnowledgeBase()
    pipeline = IngestionPipeline(
        ckb=ckb,
        entity_extractor=SimpleEntityExtractor(),
        relation_extractor=SimpleRelationExtractor(),
    )
    doc = pipeline.ingest_text(SAMPLE_CONTENT, title="Sicurezza")
    return ckb, doc


@pytest.fixture
def config(populated_ckb):
    ckb, doc = populated_ckb
    return CourseConfig(
        title="Corso Sicurezza",
        language="it",
        audience=Audience(role="operaio", seniority=Seniority.JUNIOR),
        scope=Scope(
            source_documents=[ScopeDocument(document_id=doc.id, priority=DocumentPriority.PRIMARY)],
        ),
        structure=Structure(
            target_duration_minutes=30,
            max_modules=5,
            difficulty=CourseDifficulty.BASE,
            module_format=ModuleFormat(
                include_hook=True,
                include_practice=True,
                include_recap=True,
                check_frequency=CheckFrequency.PER_CONCEPT,
            ),
        ),
        voice=VoiceConfig(
            tone=Tone.FRIENDLY,
            interaction_level=InteractionLevel.HIGH,
            flexibility=VoiceFlexibility.BALANCED,
        ),
        assessment=CourseAssessment(assessment_style=AssessmentStyle.MIXED, passing_score=0.7),
    )


@pytest.fixture
def blueprint(populated_ckb, config):
    ckb, _ = populated_ckb
    pipeline = CourseGenerationPipeline(ckb=ckb)
    return pipeline.generate_blueprint(config)


class MockSkeletonLLM:
    """Mock LLM that returns structured responses for skeleton generation.

    V15: Returns content_points structure (hook, teach_{entity}, example_{entity}, recap).
    No module_prompt or directive generation.
    """

    def generate(
        self, system_prompt: str, user_prompt: str, max_tokens: int = 4096, temperature: float = 0.3
    ) -> str:
        # V15: No module_prompt generation via LLM anymore
        return "Generated response"

    def generate_json(
        self, system_prompt: str, user_prompt: str, max_tokens: int = 4096, temperature: float = 0.1
    ) -> dict:
        # V15: Return content points structure for skeleton generation
        if "contenuti didattici" in system_prompt.lower() or "content" in system_prompt.lower():
            return {
                "hook": "Chiedi al learner: 'Hai mai lavorato senza casco perche era scomodo?'",
                "teach_DPI": "I DPI sono dispositivi di protezione individuale che proteggono dai rischi residui. Devono essere conformi alla normativa EN.",
                "example_DPI": "Un operaio in cantiere usa casco, guanti e scarpe antinfortunistiche per proteggersi da cadute oggetti, schiacciamenti e scivolamenti.",
                "teach_Valutazione dei Rischi": "La valutazione dei rischi identifica e analizza i pericoli nell'ambiente di lavoro. E propedeutica alla scelta dei DPI corretti.",
                "example_Valutazione dei Rischi": "Prima di iniziare un lavoro in quota, il responsabile analizza i rischi di caduta e sceglie imbracature e reti di sicurezza appropriate.",
                "recap": "Riassumi: DPI obbligatori, quando usarli, responsabilita del lavoratore.",
            }
        # V15: Misconceptions structure unchanged
        if "misconcezioni" in system_prompt.lower() or "misconception" in system_prompt.lower():
            return [
                {
                    "category": "terminology_confusion",
                    "description": "L'operaio confonde DPI con attrezzatura di lavoro generica",
                    "trigger_phrases": ["sono come gli attrezzi", "servono per lavorare meglio"],
                    "entity_index": 0,
                    "correction_approach": "Chiarire che i DPI proteggono DAI rischi, non facilitano il lavoro",
                },
                {
                    "category": "oversimplification",
                    "description": "Pensare che basti indossare un qualsiasi DPI per essere protetti",
                    "trigger_phrases": ["basta mettersi qualcosa", "uno vale l'altro"],
                    "entity_index": 0,
                    "correction_approach": "Spiegare che ogni DPI e specifico per un tipo di rischio",
                },
            ]
        return {}


class CaptureSkeletonPromptLLM(MockSkeletonLLM):
    def __init__(self):
        self.prompts: dict[str, str] = {}

    def generate_json(
        self, system_prompt: str, user_prompt: str, max_tokens: int = 4096, temperature: float = 0.1
    ) -> dict:
        if "contenuti didattici" in system_prompt.lower():
            self.prompts["content"] = user_prompt
        elif "misconcezioni" in system_prompt.lower():
            self.prompts["misconceptions"] = user_prompt
        return super().generate_json(
            system_prompt, user_prompt, max_tokens=max_tokens, temperature=temperature
        )


class TestSkeletonWithLLM:
    """Test V15 LLM-enhanced skeleton generation with content_points."""

    def test_llm_generates_content_points(self, populated_ckb, config, blueprint):
        """V15: Verify LLM generates content_points on TEACH beats."""
        ckb, _ = populated_ckb
        gen = SkeletonGenerator(ckb, llm=MockSkeletonLLM())
        module = gen.generate_module(blueprint.modules[0], config, 0, len(blueprint.modules))

        # LLM should generate content_points for TEACH beats
        teach_beats = [b for b in module.skeleton.beats if b.type == BeatType.TEACH]
        assert len(teach_beats) > 0, "Module should have TEACH beats"

        for beat in teach_beats:
            assert len(beat.content_points) > 0, (
                f"TEACH beat {beat.topic} should have content_points"
            )
            # Content points should have meaningful content
            for cp in beat.content_points:
                assert len(cp.point) > 0, "Content point should have text"

    def test_llm_generates_hook_content(self, populated_ckb, config, blueprint):
        """V15: Verify LLM generates hook content_points."""
        ckb, _ = populated_ckb
        gen = SkeletonGenerator(ckb, llm=MockSkeletonLLM())
        module = gen.generate_module(blueprint.modules[0], config, 0, len(blueprint.modules))

        # Hook should have content_points or topic
        hook_beats = [b for b in module.skeleton.beats if b.type == BeatType.HOOK]
        if hook_beats:
            hook = hook_beats[0]
            # Hook should have either content_points with data or a topic
            assert len(hook.content_points) > 0 or hook.topic != "", (
                "Hook beat should have content_points or topic"
            )

    def test_llm_generates_misconceptions(self, populated_ckb, config, blueprint):
        """V15: Misconceptions structure unchanged."""
        ckb, _ = populated_ckb
        gen = SkeletonGenerator(ckb, llm=MockSkeletonLLM())
        module = gen.generate_module(blueprint.modules[0], config, 0, len(blueprint.modules))

        assert len(module.anticipated_misconceptions) > 0
        # Check that misconceptions have required fields
        for m in module.anticipated_misconceptions:
            assert m.description != ""
            assert m.correction_approach != ""

    def test_llm_misconceptions_have_categories(self, populated_ckb, config, blueprint):
        """V15: Misconceptions have proper categories."""
        ckb, _ = populated_ckb
        gen = SkeletonGenerator(ckb, llm=MockSkeletonLLM())
        module = gen.generate_module(blueprint.modules[0], config, 0, len(blueprint.modules))

        categories = {m.category for m in module.anticipated_misconceptions}
        # Should have specific categories from LLM, not just terminology_confusion
        assert len(categories) >= 1

    def test_beats_still_have_correct_structure(self, populated_ckb, config, blueprint):
        """V15: Beat types structure unchanged."""
        ckb, _ = populated_ckb
        gen = SkeletonGenerator(ckb, llm=MockSkeletonLLM())
        module = gen.generate_module(blueprint.modules[0], config, 0, len(blueprint.modules))

        beat_types = [b.type for b in module.skeleton.beats]
        assert BeatType.HOOK in beat_types
        assert BeatType.TEACH in beat_types
        assert BeatType.RECAP in beat_types

    def test_check_beats_have_question(self, populated_ckb, config, blueprint):
        """V15: CHECK beats have question and expected_answer instead of interaction."""
        ckb, _ = populated_ckb
        gen = SkeletonGenerator(ckb, llm=MockSkeletonLLM())
        module = gen.generate_module(blueprint.modules[0], config, 0, len(blueprint.modules))

        check_beats = [b for b in module.skeleton.beats if b.type == BeatType.CHECK]
        for beat in check_beats:
            assert beat.question is not None, f"CHECK beat {beat.topic} should have question"
            assert beat.question != "", "Question should not be empty"
            assert beat.expected_answer is not None, (
                f"CHECK beat {beat.topic} should have expected_answer"
            )

    def test_llm_prompt_includes_typed_regeneration_guidance(
        self, populated_ckb, config, blueprint
    ):
        ckb, _ = populated_ckb
        config.admin_instructions = AdminInstructions(
            regeneration_contract={
                "regeneration_scope": "beats_subset",
                "target_beat_indices": [0, 1],
                "rewrite_mode": "simplify",
                "preserve": ["assessment"],
                "target_bloom_level": "analyze",
                "retrieval_scope": "module_plus_neighbors",
                "instructions": "Rendi i beat piu operativi e piu semplici",
                "reason": "Allineamento editoriale",
            }
        )
        llm = CaptureSkeletonPromptLLM()
        gen = SkeletonGenerator(ckb, llm=llm)

        gen.generate_module(blueprint.modules[0], config, 0, len(blueprint.modules))

        prompt = llm.prompts["content"]
        assert "Typed regeneration guidance:" in prompt
        assert "prompt_target: skeleton_content_points" in prompt
        assert "regeneration_scope: beats_subset" in prompt
        assert "target_beat_indices: [0, 1]" in prompt
        assert "rewrite_mode: simplify" in prompt
        assert "target_bloom_level: analyze" in prompt
        assert "retrieval_scope: module_plus_neighbors" in prompt
        assert "preserve: ['assessment']" in prompt
        assert "instructions: Rendi i beat piu operativi e piu semplici" in prompt


class TestSkeletonBackwardCompat:
    """Test V15 template fallback when LLM unavailable or fails."""

    def test_works_without_llm(self, populated_ckb, config, blueprint):
        """V15: Generator works without LLM (template fallback)."""
        ckb, _ = populated_ckb
        gen = SkeletonGenerator(ckb)  # No LLM
        module = gen.generate_module(blueprint.modules[0], config, 0, len(blueprint.modules))

        assert len(module.skeleton.beats) > 0
        assert len(module.objectives) > 0

    def test_llm_error_falls_back_to_template(self, populated_ckb, config, blueprint):
        """V15: LLM errors fall back to template generation."""
        ckb, _ = populated_ckb
        failing_llm = MagicMock()
        failing_llm.generate.side_effect = Exception("API Error")
        failing_llm.generate_json.side_effect = Exception("API Error")

        gen = SkeletonGenerator(ckb, llm=failing_llm)
        module = gen.generate_module(blueprint.modules[0], config, 0, len(blueprint.modules))

        # Should still work via template fallback
        assert len(module.skeleton.beats) > 0
        assert len(module.anticipated_misconceptions) >= 0

    def test_empty_llm_response_falls_back(self, populated_ckb, config, blueprint):
        """V15: Empty LLM responses fall back to templates."""
        ckb, _ = populated_ckb
        empty_llm = MagicMock()
        empty_llm.generate.return_value = ""
        empty_llm.generate_json.return_value = {}

        gen = SkeletonGenerator(ckb, llm=empty_llm)
        module = gen.generate_module(blueprint.modules[0], config, 0, len(blueprint.modules))

        # Should fall back to templates when LLM returns empty
        assert len(module.skeleton.beats) > 0
