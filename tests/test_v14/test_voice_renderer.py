"""Tests for VoiceRenderer — transforms CoursePackage → VoiceRuntimePackage."""

from pathlib import Path

import pytest

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.generation.pipeline import CourseGenerationPipeline
from vopa.v14.ingestion.pipeline import (
    IngestionPipeline,
    SimpleEntityExtractor,
    SimpleRelationExtractor,
)
from vopa.v14.models.enums import BeatType
from vopa.v14.models.voice import (
    BeatInteraction,
    VoiceDeliveryConfig,
    VoiceRuntimePackage,
)
from vopa.v14.rendering.voice_renderer import VoiceRenderer

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _build_course_package(ckb, mock_embeddings):
    """Ingest fixture docs and generate a CoursePackage."""
    pipeline = IngestionPipeline(
        ckb=ckb,
        entity_extractor=SimpleEntityExtractor(),
        relation_extractor=SimpleRelationExtractor(),
        embedding_provider=mock_embeddings,
    )
    docs = []
    for fixture_file, title in [
        ("doc_haccp.md", "Sistema HACCP"),
        ("doc_sicurezza.md", "Sicurezza sul Lavoro"),
        ("doc_qualita.md", "Gestione Qualità"),
    ]:
        filepath = FIXTURES_DIR / fixture_file
        text = filepath.read_text(encoding="utf-8")
        doc = pipeline.ingest_text(text, title=title)
        docs.append(doc)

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
        Seniority,
        Tone,
        VoiceFlexibility,
    )

    config = CourseConfig(
        title="Corso Sicurezza e Qualità",
        language="it",
        audience=Audience(
            role="responsabile qualità",
            seniority=Seniority.MID,
            department="Qualità e Sicurezza",
            learning_context="Formazione obbligatoria",
        ),
        scope=Scope(
            source_documents=[
                ScopeDocument(document_id=d.id, priority=DocumentPriority.PRIMARY) for d in docs
            ],
        ),
        structure=Structure(
            target_duration_minutes=45,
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

    gen_pipeline = CourseGenerationPipeline(ckb=ckb)
    return gen_pipeline.generate_full(config)


@pytest.fixture
def course_package(mock_embeddings):
    """Fixture: generate a CoursePackage from Italian fixture docs."""
    ckb = CompanyKnowledgeBase()
    return _build_course_package(ckb, mock_embeddings), ckb


class TestVoiceRendererTemplate:
    """Template mode tests (no LLM)."""

    def test_basic_render_produces_voice_package(self, course_package):
        package, ckb = course_package
        renderer = VoiceRenderer(ckb=ckb)
        voice_config = VoiceDeliveryConfig(agent_name="Marco")

        result = renderer.render(package, voice_config)

        assert isinstance(result, VoiceRuntimePackage)
        assert result.source_package_id == package.id
        assert len(result.modules) == len(package.modules)

    def test_every_beat_has_directive(self, course_package):
        package, ckb = course_package
        renderer = VoiceRenderer(ckb=ckb)
        voice_config = VoiceDeliveryConfig()

        result = renderer.render(package, voice_config)

        for vm in result.modules:
            for vb in vm.voice_beats:
                assert vb.agent_directive, f"Empty directive for beat {vb.source_beat_id}"

    def test_system_prompt_generated(self, course_package):
        package, ckb = course_package
        renderer = VoiceRenderer(ckb=ckb)
        voice_config = VoiceDeliveryConfig()

        result = renderer.render(package, voice_config)

        assert result.agent_system_prompt
        assert len(result.agent_system_prompt) > 50

    def test_module_prompt_generated(self, course_package):
        package, ckb = course_package
        renderer = VoiceRenderer(ckb=ckb)
        voice_config = VoiceDeliveryConfig()

        result = renderer.render(package, voice_config)

        for vm in result.modules:
            assert vm.module_prompt, f"Empty module prompt for {vm.source_module_id}"

    def test_check_beats_have_interaction(self, course_package):
        package, ckb = course_package
        renderer = VoiceRenderer(ckb=ckb)
        voice_config = VoiceDeliveryConfig()

        result = renderer.render(package, voice_config)

        for vm in result.modules:
            for vb in vm.voice_beats:
                # Find corresponding source beat
                for module in package.modules:
                    for beat in module.skeleton.beats:
                        if beat.id == vb.source_beat_id and beat.type in (
                            BeatType.CHECK,
                            BeatType.PRACTICE,
                        ):
                            assert vb.interaction is not None, (
                                f"CHECK/PRACTICE beat {beat.id} has no interaction"
                            )
                            assert isinstance(vb.interaction, BeatInteraction)
                            assert vb.interaction.on_correct is not None
                            assert vb.interaction.on_partial is not None
                            assert vb.interaction.on_incorrect is not None

    def test_pacing_values(self, course_package):
        package, ckb = course_package
        renderer = VoiceRenderer(ckb=ckb)
        voice_config = VoiceDeliveryConfig()

        result = renderer.render(package, voice_config)

        for vm in result.modules:
            for vb in vm.voice_beats:
                assert "duration_seconds" in vb.pacing
                assert "pause_after" in vb.pacing
                assert vb.pacing["duration_seconds"] > 0
                assert isinstance(vb.pacing["pause_after"], bool)

    def test_source_beat_id_linking(self, course_package):
        package, ckb = course_package
        renderer = VoiceRenderer(ckb=ckb)
        voice_config = VoiceDeliveryConfig()

        result = renderer.render(package, voice_config)

        # Collect all source beat IDs from CoursePackage
        all_beat_ids = set()
        for module in package.modules:
            for beat in module.skeleton.beats:
                all_beat_ids.add(beat.id)

        # Every VoiceBeat.source_beat_id must exist in CoursePackage
        for vm in result.modules:
            for vb in vm.voice_beats:
                assert vb.source_beat_id in all_beat_ids, (
                    f"VoiceBeat references unknown beat {vb.source_beat_id}"
                )

    def test_voice_config_affects_output(self, course_package):
        package, ckb = course_package
        renderer = VoiceRenderer(ckb=ckb)

        result_a = renderer.render(package, VoiceDeliveryConfig(agent_name="Marco"))
        result_b = renderer.render(package, VoiceDeliveryConfig(agent_name="Laura"))

        # Different agent names → different system prompts
        assert "Marco" in result_a.agent_system_prompt
        assert "Laura" in result_b.agent_system_prompt
        assert result_a.agent_system_prompt != result_b.agent_system_prompt


class TestVoiceRendererLLM:
    """LLM-enhanced rendering tests."""

    def test_llm_enhanced_render(self, course_package, mock_llm):
        package, ckb = course_package
        renderer = VoiceRenderer(ckb=ckb, llm=mock_llm)
        voice_config = VoiceDeliveryConfig()

        result = renderer.render(package, voice_config)

        assert isinstance(result, VoiceRuntimePackage)
        assert result.agent_system_prompt
        assert len(result.modules) == len(package.modules)
        for vm in result.modules:
            assert vm.module_prompt
            for vb in vm.voice_beats:
                assert vb.agent_directive

    def test_llm_failure_falls_back(self, course_package):
        """A failing LLM should still produce valid output via templates."""
        package, ckb = course_package

        class FailingLLM:
            def generate(self, *a, **kw):
                raise RuntimeError("LLM unavailable")

            def generate_json(self, *a, **kw):
                raise RuntimeError("LLM unavailable")

        renderer = VoiceRenderer(ckb=ckb, llm=FailingLLM())
        voice_config = VoiceDeliveryConfig()

        result = renderer.render(package, voice_config)

        assert isinstance(result, VoiceRuntimePackage)
        assert result.agent_system_prompt
        assert len(result.modules) > 0
        for vm in result.modules:
            for vb in vm.voice_beats:
                assert vb.agent_directive
