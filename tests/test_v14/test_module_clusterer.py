"""Tests for content-based Bloom level assignment in ModuleClusterer."""

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.generation.module_clusterer import ModuleCluster, ModuleClusterer
from vopa.v14.models.blueprint import ResolvedScope
from vopa.v14.models.ckb import Entity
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
    BloomLevel,
    CheckFrequency,
    CourseDifficulty,
    DocumentPriority,
    EntityType,
    InteractionLevel,
    Seniority,
    Tone,
    VoiceFlexibility,
)


# ── Helpers ──


def _make_entity(ckb, name, entity_type=EntityType.CONCEPT, eid=None):
    e = Entity(canonical_name=name, entity_type=entity_type)
    if eid:
        e.id = eid
    return ckb.add_entity(e)


def _make_config(max_bloom=BloomLevel.CREATE, max_modules=5):
    return CourseConfig(
        title="Test",
        language="it",
        audience=Audience(role="tester", seniority=Seniority.MID),
        scope=Scope(source_documents=[
            ScopeDocument(document_id="doc1", priority=DocumentPriority.PRIMARY),
        ]),
        structure=Structure(
            target_duration_minutes=30,
            max_modules=max_modules,
            difficulty=CourseDifficulty.INTERMEDIATE,
            max_bloom_level=max_bloom,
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


class TestContentBasedBloom:
    """Tests for content-based Bloom level assignment."""

    def test_procedure_entity_gets_apply(self):
        """A cluster with only PROCEDURE entities should get APPLY."""
        ckb = CompanyKnowledgeBase()
        e1 = _make_entity(ckb, "Install Software", EntityType.PROCEDURE)
        e2 = _make_entity(ckb, "Configure System", EntityType.PROCEDURE)

        cluster = ModuleCluster()
        cluster.entity_ids = [e1.id, e2.id]

        clusterer = ModuleClusterer(ckb=ckb)
        config = _make_config()
        clusterer._assign_bloom_levels([cluster], config)

        assert cluster.bloom_level == BloomLevel.APPLY

    def test_term_entity_gets_remember(self):
        """A cluster with only TERM entities should get REMEMBER."""
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Glossary Term", EntityType.TERM)

        cluster = ModuleCluster()
        cluster.entity_ids = [e.id]

        clusterer = ModuleClusterer(ckb=ckb)
        config = _make_config()
        clusterer._assign_bloom_levels([cluster], config)

        assert cluster.bloom_level == BloomLevel.REMEMBER

    def test_concept_entity_gets_understand(self):
        """A cluster with CONCEPT entities should get UNDERSTAND."""
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Core Concept", EntityType.CONCEPT)

        cluster = ModuleCluster()
        cluster.entity_ids = [e.id]

        clusterer = ModuleClusterer(ckb=ckb)
        config = _make_config()
        clusterer._assign_bloom_levels([cluster], config)

        assert cluster.bloom_level == BloomLevel.UNDERSTAND

    def test_policy_entity_gets_evaluate(self):
        """A cluster with POLICY entities should get EVALUATE."""
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Safety Policy", EntityType.POLICY)

        cluster = ModuleCluster()
        cluster.entity_ids = [e.id]

        clusterer = ModuleClusterer(ckb=ckb)
        config = _make_config()
        clusterer._assign_bloom_levels([cluster], config)

        assert cluster.bloom_level == BloomLevel.EVALUATE

    def test_metric_entity_gets_analyze(self):
        """A cluster with METRIC entities should get ANALYZE."""
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "KPI Dashboard", EntityType.METRIC)

        cluster = ModuleCluster()
        cluster.entity_ids = [e.id]

        clusterer = ModuleClusterer(ckb=ckb)
        config = _make_config()
        clusterer._assign_bloom_levels([cluster], config)

        assert cluster.bloom_level == BloomLevel.ANALYZE

    def test_tool_entity_gets_apply(self):
        """A cluster with TOOL entities should get APPLY."""
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Monitoring Tool", EntityType.TOOL)

        cluster = ModuleCluster()
        cluster.entity_ids = [e.id]

        clusterer = ModuleClusterer(ckb=ckb)
        config = _make_config()
        clusterer._assign_bloom_levels([cluster], config)

        assert cluster.bloom_level == BloomLevel.APPLY

    def test_mixed_type_uses_dominant(self):
        """A cluster with mixed types should use the dominant entity type."""
        ckb = CompanyKnowledgeBase()
        # 2 procedures, 1 term → dominant is PROCEDURE → APPLY
        e1 = _make_entity(ckb, "Step 1", EntityType.PROCEDURE)
        e2 = _make_entity(ckb, "Step 2", EntityType.PROCEDURE)
        e3 = _make_entity(ckb, "Def Term", EntityType.TERM)

        cluster = ModuleCluster()
        cluster.entity_ids = [e1.id, e2.id, e3.id]

        clusterer = ModuleClusterer(ckb=ckb)
        config = _make_config()
        clusterer._assign_bloom_levels([cluster], config)

        assert cluster.bloom_level == BloomLevel.APPLY

    def test_fallback_when_no_entity_type(self):
        """When entities have no recognized type, fall back to position-based."""
        ckb = CompanyKnowledgeBase()
        # Create entity with no type by manipulating after creation
        e = _make_entity(ckb, "Unknown")
        entity = ckb.get_entity(e.id)
        entity.entity_type = None  # Remove type

        cluster = ModuleCluster()
        cluster.entity_ids = [e.id]

        clusterer = ModuleClusterer(ckb=ckb)
        config = _make_config()
        clusterer._assign_bloom_levels([cluster], config)

        # Should still get a valid Bloom level (position-based fallback)
        assert isinstance(cluster.bloom_level, BloomLevel)

    def test_bloom_clamped_to_max_level(self):
        """Content-based level should be clamped to config max_bloom_level."""
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Policy Doc", EntityType.POLICY)

        cluster = ModuleCluster()
        cluster.entity_ids = [e.id]

        clusterer = ModuleClusterer(ckb=ckb)
        # Max is UNDERSTAND → EVALUATE should be clamped
        config = _make_config(max_bloom=BloomLevel.UNDERSTAND)
        clusterer._assign_bloom_levels([cluster], config)

        assert cluster.bloom_level == BloomLevel.UNDERSTAND

    def test_reference_entity_gets_remember(self):
        """A cluster with REFERENCE entities should get REMEMBER."""
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Standard Ref", EntityType.REFERENCE)

        cluster = ModuleCluster()
        cluster.entity_ids = [e.id]

        clusterer = ModuleClusterer(ckb=ckb)
        config = _make_config()
        clusterer._assign_bloom_levels([cluster], config)

        assert cluster.bloom_level == BloomLevel.REMEMBER
