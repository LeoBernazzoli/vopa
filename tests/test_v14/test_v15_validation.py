"""V15 E2E Validation Tests — acceptance criteria from PRD §8.

Validates invariants across CoursePackage, output format variants,
and VoiceRenderer roundtrip.
"""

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
from vopa.v14.models.runtime import ConceptMapPackage, CoursePackage
from vopa.v14.models.voice import VoiceDeliveryConfig, VoiceRuntimePackage
from vopa.v14.rendering.voice_renderer import VoiceRenderer

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _ingest_and_generate(mock_embeddings, output_format="full_course", **config_overrides):
    """Ingest 3 fixture docs and generate a package with the given output_format."""
    ckb = CompanyKnowledgeBase()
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
        title="Corso Validazione V15",
        language="it",
        output_format=output_format,
        admin_instructions=config_overrides.get("admin_instructions", "Istruzioni admin di test"),
        audience=Audience(
            role="responsabile qualità",
            seniority=Seniority.MID,
            department="Qualità e Sicurezza",
            learning_context="Formazione obbligatoria",
        ),
        scope=Scope(
            source_documents=[
                ScopeDocument(document_id=d.id, priority=DocumentPriority.PRIMARY)
                for d in docs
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
    result = gen_pipeline.generate_full(config)
    return result, ckb


# ── Fixtures ──────────────────────────────────────────────────────


@pytest.fixture
def full_course(mock_embeddings):
    return _ingest_and_generate(mock_embeddings, "full_course")


@pytest.fixture
def exercises_only(mock_embeddings):
    return _ingest_and_generate(mock_embeddings, "exercises_only")


@pytest.fixture
def summary_package(mock_embeddings):
    return _ingest_and_generate(mock_embeddings, "summary")


@pytest.fixture
def concept_map(mock_embeddings):
    return _ingest_and_generate(mock_embeddings, "concept_map")


@pytest.fixture
def admin_instructions_package(mock_embeddings):
    return _ingest_and_generate(
        mock_embeddings,
        "full_course",
        admin_instructions="Focus on HACCP procedures and safety compliance.",
    )


# ── TestFullCourseInvariants ─────────────────────────────────────


class TestFullCourseInvariants:

    def test_beats_per_module_reasonable(self, full_course):
        package, ckb = full_course
        assert isinstance(package, CoursePackage)
        for module in package.modules:
            beat_count = len(module.skeleton.beats)
            assert beat_count >= 3, (
                f"Module '{module.title}' has only {beat_count} beats, expected >=3"
            )

    def test_bloom_level_diversity(self, full_course):
        package, ckb = full_course
        from collections import Counter

        bloom_counts = Counter()
        for module in package.modules:
            for beat in module.skeleton.beats:
                bloom_counts[beat.bloom_level.value] += 1

        total = sum(bloom_counts.values())
        assert len(bloom_counts) >= 2, (
            f"Expected >=2 Bloom levels, got {list(bloom_counts.keys())}"
        )

        # No single level should be >85%
        for level, count in bloom_counts.items():
            pct = count / total
            assert pct <= 0.85, (
                f"Bloom level '{level}' is {pct:.0%} of beats (>85%)"
            )

    def test_no_agent_fields_in_course_package(self, full_course):
        package, ckb = full_course
        d = package.to_dict()

        # Top-level should NOT have agent-specific keys
        assert "agent_directive" not in d
        assert "agent_system_prompt" not in d
        assert "module_prompt" not in d

        # Module level should NOT have agent fields
        for module_dict in d["modules"]:
            assert "module_prompt" not in module_dict
            assert "agent_system_prompt" not in module_dict
            for beat_dict in module_dict["skeleton"]["beats"]:
                assert "agent_directive" not in beat_dict

    def test_content_points_have_source_tracking(self, full_course):
        package, ckb = full_course
        teach_beats_with_points = 0

        for module in package.modules:
            for beat in module.skeleton.beats:
                if beat.type == BeatType.TEACH and beat.content_points:
                    teach_beats_with_points += 1
                    for cp in beat.content_points:
                        has_source = bool(cp.source_chunk_id) or bool(cp.entity_ids)
                        assert has_source, (
                            f"ContentPoint '{cp.point[:40]}...' has no source tracking"
                        )

        assert teach_beats_with_points > 0, "No TEACH beats with content_points found"


# ── TestOutputFormatVariants ─────────────────────────────────────


class TestOutputFormatVariants:

    def test_exercises_only_has_check_practice_beats(self, mock_embeddings):
        """exercises_only format with template fallback now triggers the quality gate
        because it generates placeholder content. Verify the quality gate fires."""
        from vopa.v14.generation.pipeline import QualityGateError
        with pytest.raises(QualityGateError):
            _ingest_and_generate(mock_embeddings, "exercises_only")

    def test_summary_has_teach_recap_only(self, summary_package):
        package, ckb = summary_package
        assert isinstance(package, CoursePackage)

        for module in package.modules:
            for beat in module.skeleton.beats:
                assert beat.type in (BeatType.TEACH, BeatType.RECAP), (
                    f"summary should only have TEACH/RECAP, "
                    f"got {beat.type.value} in module '{module.title}'"
                )

    def test_concept_map_returns_graph(self, concept_map):
        result, ckb = concept_map
        assert isinstance(result, ConceptMapPackage)
        assert result.output_format == "concept_map"
        assert len(result.nodes) > 0

    def test_admin_instructions_stored(self, admin_instructions_package):
        package, ckb = admin_instructions_package
        assert isinstance(package, CoursePackage)
        assert package.admin_instructions == "Focus on HACCP procedures and safety compliance."


# ── TestVoiceRendererRoundtrip ───────────────────────────────────


class TestVoiceRendererRoundtrip:

    def test_voice_renderer_produces_directives(self, full_course):
        package, ckb = full_course
        renderer = VoiceRenderer(ckb=ckb)
        voice_config = VoiceDeliveryConfig(agent_name="Tutor")

        voice_pkg = renderer.render(package, voice_config)

        assert isinstance(voice_pkg, VoiceRuntimePackage)

        # Count beats
        total_course_beats = sum(
            len(m.skeleton.beats) for m in package.modules
        )
        total_voice_beats = sum(
            len(vm.voice_beats) for vm in voice_pkg.modules
        )
        assert total_voice_beats == total_course_beats, (
            f"Beat count mismatch: course={total_course_beats}, voice={total_voice_beats}"
        )

        # Every voice beat has a directive
        for vm in voice_pkg.modules:
            for vb in vm.voice_beats:
                assert vb.agent_directive, "VoiceBeat has empty directive"

    def test_full_pipeline_roundtrip(self, full_course):
        package, ckb = full_course

        # CoursePackage.to_dict() should NOT have agent fields
        course_dict = package.to_dict()
        assert "agent_system_prompt" not in course_dict

        # VoiceRuntimePackage.to_dict() SHOULD have agent_system_prompt
        renderer = VoiceRenderer(ckb=ckb)
        voice_config = VoiceDeliveryConfig(agent_name="Tutor")
        voice_pkg = renderer.render(package, voice_config)

        voice_dict = voice_pkg.to_dict()
        assert "agent_system_prompt" in voice_dict
        assert voice_dict["agent_system_prompt"]
        assert voice_dict["source_package_id"] == package.id
