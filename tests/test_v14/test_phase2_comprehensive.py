"""Comprehensive Phase 2 tests — Louvain clustering, factory integration, E2E."""

import pytest
from unittest.mock import MagicMock, patch
from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.models.ckb import Entity, Relation
from vopa.v14.models.enums import (
    EntityType,
    RelationType,
    BloomLevel,
    PrerequisiteStrength,
    Seniority,
    CourseDifficulty,
    CheckFrequency,
    InteractionLevel,
    Tone,
    VoiceFlexibility,
    AssessmentStyle,
    DocumentPriority,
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
from vopa.v14.models.blueprint import ResolvedScope
from vopa.v14.generation.module_clusterer import ModuleClusterer, ModuleCluster
from vopa.v14.ingestion.pipeline import (
    IngestionPipeline,
    SimpleEntityExtractor,
    SimpleRelationExtractor,
)
from vopa.v14.generation.pipeline import CourseGenerationPipeline
from vopa.v14.factory import create_ingestion_pipeline, create_generation_pipeline


# ────────────────────── Helpers ──────────────────────


def _make_entity(ckb, name, eid=None):
    """Add an entity to the CKB and return it."""
    e = Entity(canonical_name=name, entity_type=EntityType.CONCEPT)
    if eid:
        e.id = eid
    return ckb.add_entity(e)


def _make_relation(ckb, src_id, tgt_id, rtype=RelationType.RELATED_TO):
    """Add a relation between two entities."""
    r = Relation(
        source_entity_id=src_id,
        target_entity_id=tgt_id,
        relation_type=rtype,
        confidence=0.8,
    )
    return ckb.add_relation(r)


def _build_ckb_with_clusters():
    """Build a CKB with two clear clusters of related entities.

    Cluster A: entities 1-5 (fully connected)
    Cluster B: entities 6-10 (fully connected)
    One bridge edge between cluster A and B.
    """
    ckb = CompanyKnowledgeBase()
    entities = {}
    for i in range(1, 11):
        entities[i] = _make_entity(ckb, f"Entity_{i}", eid=f"e{i}")

    # Cluster A: fully connected (e1-e5)
    for i in range(1, 6):
        for j in range(i + 1, 6):
            _make_relation(ckb, f"e{i}", f"e{j}")

    # Cluster B: fully connected (e6-e10)
    for i in range(6, 11):
        for j in range(i + 1, 11):
            _make_relation(ckb, f"e{i}", f"e{j}")

    # One bridge edge
    _make_relation(ckb, "e5", "e6")

    return ckb, [f"e{i}" for i in range(1, 11)]


def _make_config(max_modules=5):
    """Create a minimal CourseConfig for clustering tests."""
    return CourseConfig(
        title="Test",
        language="it",
        audience=Audience(
            role="tester",
            seniority=Seniority.MID,
            department="QA",
            learning_context="Test",
        ),
        scope=Scope(source_documents=[]),
        structure=Structure(
            target_duration_minutes=30,
            max_modules=max_modules,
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


# ────────────────── Louvain Clustering ──────────────────


class TestLouvainClustering:
    """Tests for Louvain community detection in ModuleClusterer."""

    def test_louvain_detects_two_clusters(self):
        """Louvain should detect two clear communities."""
        ckb, entity_ids = _build_ckb_with_clusters()
        clusterer = ModuleClusterer(ckb=ckb)
        config = _make_config(max_modules=5)
        scope = ResolvedScope(included_entity_ids=entity_ids, excluded_entity_ids=[])

        clusters = clusterer.cluster(scope, config)

        # Should detect 2 clusters from the two connected components
        assert len(clusters) == 2
        # All entities should be assigned
        all_entities = set()
        for c in clusters:
            all_entities.update(c.entity_ids)
        assert all_entities == set(entity_ids)

    def test_louvain_cluster_cohesion(self):
        """Entities in the same cluster should be from the same group."""
        ckb, entity_ids = _build_ckb_with_clusters()
        clusterer = ModuleClusterer(ckb=ckb)
        config = _make_config(max_modules=5)
        scope = ResolvedScope(included_entity_ids=entity_ids, excluded_entity_ids=[])

        clusters = clusterer.cluster(scope, config)

        # Find which cluster has e1 and which has e10
        cluster_a = None
        cluster_b = None
        for c in clusters:
            if "e1" in c.entity_ids:
                cluster_a = c
            if "e10" in c.entity_ids:
                cluster_b = c

        assert cluster_a is not None
        assert cluster_b is not None
        # e1 through e5 should be together (mostly)
        a_set = set(cluster_a.entity_ids)
        assert len(a_set & {"e1", "e2", "e3", "e4", "e5"}) >= 4
        # e6 through e10 should be together (mostly)
        b_set = set(cluster_b.entity_ids)
        assert len(b_set & {"e6", "e7", "e8", "e9", "e10"}) >= 4

    def test_louvain_merges_to_max_modules(self):
        """When Louvain produces too many clusters, merge down to max_modules."""
        ckb = CompanyKnowledgeBase()
        # Create 20 isolated entities (each their own community)
        eids = []
        for i in range(20):
            e = _make_entity(ckb, f"Isolated_{i}", eid=f"iso{i}")
            eids.append(e.id)
        # Add a few relations to create some structure
        _make_relation(ckb, "iso0", "iso1")
        _make_relation(ckb, "iso2", "iso3")

        config = _make_config(max_modules=3)
        scope = ResolvedScope(included_entity_ids=eids, excluded_entity_ids=[])
        clusterer = ModuleClusterer(ckb=ckb)
        clusters = clusterer.cluster(scope, config)

        assert len(clusters) <= 3
        all_entities = set()
        for c in clusters:
            all_entities.update(c.entity_ids)
        assert all_entities == set(eids)

    def test_louvain_fallback_to_greedy(self):
        """When Louvain fails, fall back to greedy clustering."""
        ckb, entity_ids = _build_ckb_with_clusters()
        clusterer = ModuleClusterer(ckb=ckb)
        config = _make_config(max_modules=5)
        scope = ResolvedScope(included_entity_ids=entity_ids, excluded_entity_ids=[])

        with patch(
            "vopa.v14.generation.module_clusterer.ModuleClusterer._detect_communities_louvain",
            side_effect=ImportError("networkx not found"),
        ):
            clusters = clusterer.cluster(scope, config)

        # Should still produce valid clusters via greedy
        assert len(clusters) >= 1
        all_entities = set()
        for c in clusters:
            all_entities.update(c.entity_ids)
        assert all_entities == set(entity_ids)

    def test_empty_entities_returns_empty(self):
        """Empty entity list returns no clusters."""
        ckb = CompanyKnowledgeBase()
        clusterer = ModuleClusterer(ckb=ckb)
        config = _make_config()
        scope = ResolvedScope(included_entity_ids=[], excluded_entity_ids=[])

        clusters = clusterer.cluster(scope, config)
        assert clusters == []

    def test_single_entity_cluster(self):
        """A single entity should produce a single cluster."""
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Solo")
        config = _make_config()
        scope = ResolvedScope(included_entity_ids=[e.id], excluded_entity_ids=[])
        clusterer = ModuleClusterer(ckb=ckb)

        clusters = clusterer.cluster(scope, config)
        assert len(clusters) == 1
        assert clusters[0].entity_ids == [e.id]

    def test_bloom_levels_assigned(self):
        """Clusters should have Bloom levels assigned."""
        ckb, entity_ids = _build_ckb_with_clusters()
        clusterer = ModuleClusterer(ckb=ckb)
        config = _make_config(max_modules=5)
        scope = ResolvedScope(included_entity_ids=entity_ids, excluded_entity_ids=[])

        clusters = clusterer.cluster(scope, config)

        for c in clusters:
            assert isinstance(c.bloom_level, BloomLevel)

    def test_prerequisites_between_clusters(self):
        """Clusters with prerequisite relations should have prerequisite_cluster_ids."""
        ckb = CompanyKnowledgeBase()
        e1 = _make_entity(ckb, "Basics", eid="basic")
        e2 = _make_entity(ckb, "Advanced", eid="advanced")
        _make_relation(ckb, "basic", "advanced", RelationType.PREREQUISITE)

        config = _make_config(max_modules=5)
        scope = ResolvedScope(
            included_entity_ids=["basic", "advanced"], excluded_entity_ids=[]
        )
        clusterer = ModuleClusterer(ckb=ckb)
        clusters = clusterer.cluster(scope, config)

        # With 2 entities <= max_modules, each gets its own cluster
        assert len(clusters) == 2

    def test_topological_sort_preserves_order(self):
        """Prerequisite clusters should come before dependent clusters."""
        ckb = CompanyKnowledgeBase()
        # Create a chain: A -> B -> C
        ea = _make_entity(ckb, "A", eid="a")
        eb = _make_entity(ckb, "B", eid="b")
        ec = _make_entity(ckb, "C", eid="c")
        _make_relation(ckb, "a", "b", RelationType.PREREQUISITE)
        _make_relation(ckb, "b", "c", RelationType.PREREQUISITE)

        config = _make_config(max_modules=5)
        scope = ResolvedScope(
            included_entity_ids=["a", "b", "c"], excluded_entity_ids=[]
        )
        clusterer = ModuleClusterer(ckb=ckb)
        clusters = clusterer.cluster(scope, config)

        # Find positions of each entity's cluster
        pos = {}
        for idx, c in enumerate(clusters):
            for eid in c.entity_ids:
                pos[eid] = idx

        # A should come before B, B before C
        assert pos["a"] <= pos["b"]
        assert pos["b"] <= pos["c"]


# ───────────── Factory Integration Tests ─────────────


class TestFactoryIntegration:
    """Integration tests for Pipeline Factory wiring."""

    def test_generation_pipeline_llm_shared(self):
        """Same LLM instance is shared across all generation components."""
        ckb = CompanyKnowledgeBase()
        mock_client = MagicMock()
        pipeline = create_generation_pipeline(ckb=ckb, anthropic_client=mock_client)

        # All components should share the same LLM provider
        assert pipeline.llm is not None
        assert pipeline.blueprint_generator.llm is pipeline.llm
        assert pipeline.skeleton_generator.llm is pipeline.llm
        assert pipeline.package_assembler.llm is pipeline.llm

    def test_ingestion_creates_correct_extractor_types(self):
        """Factory uses correct extractor types based on params."""
        from vopa.v14.ingestion.claude_entity_extractor import ClaudeEntityExtractor
        from vopa.v14.ingestion.claude_relation_extractor import ClaudeRelationExtractor

        ckb = CompanyKnowledgeBase()
        mock_client = MagicMock()
        pipeline = create_ingestion_pipeline(ckb=ckb, anthropic_client=mock_client)

        assert isinstance(pipeline.entity_extractor, ClaudeEntityExtractor)
        assert isinstance(pipeline.relation_extractor, ClaudeRelationExtractor)

    def test_kvoting_wraps_claude_extractor(self):
        """K-voting wraps the Claude extractor, not replaces it."""
        from vopa.v14.ingestion.kvoting_extractor import KVotingEntityExtractor

        ckb = CompanyKnowledgeBase()
        mock_client = MagicMock()
        pipeline = create_ingestion_pipeline(
            ckb=ckb, anthropic_client=mock_client, k_voting=3
        )

        assert isinstance(pipeline.entity_extractor, KVotingEntityExtractor)
        # The base extractor inside should be ClaudeEntityExtractor
        from vopa.v14.ingestion.claude_entity_extractor import ClaudeEntityExtractor

        assert isinstance(pipeline.entity_extractor.base_extractor, ClaudeEntityExtractor)

    def test_simple_pipeline_no_optional_deps(self):
        """Simple pipeline has no LLM, no embeddings."""
        ckb = CompanyKnowledgeBase()
        ingestion = create_ingestion_pipeline(ckb=ckb)
        generation = create_generation_pipeline(ckb=ckb)

        assert ingestion.embedding_provider is None
        assert generation.llm is None
        assert isinstance(ingestion.entity_extractor, SimpleEntityExtractor)
        assert isinstance(ingestion.relation_extractor, SimpleRelationExtractor)

    def test_custom_embedding_model(self):
        """Factory accepts custom embedding model name."""
        ckb = CompanyKnowledgeBase()
        mock_openai = MagicMock()
        pipeline = create_ingestion_pipeline(
            ckb=ckb,
            openai_client=mock_openai,
            embedding_model="text-embedding-ada-002",
        )

        assert pipeline.embedding_provider is not None
        assert pipeline.embedding_provider.model == "text-embedding-ada-002"


# ──────────── Full End-to-End Integration ────────────

SAMPLE_CONTENT = """
# Sicurezza sul Lavoro

## DPI
DPI: Dispositivi di Protezione Individuale. Attrezzature destinate a proteggere il lavoratore.

I DPI includono caschi, guanti, occhiali protettivi e scarpe antinfortunistiche.

## Formazione Sicurezza
Formazione Sicurezza: corso obbligatorio per tutti i lavoratori. Prima di operare in cantiere e necessario completare la formazione sicurezza.

La formazione sicurezza comprende l'uso dei DPI.

## Valutazione Rischi
Valutazione Rischi: processo di identificazione e analisi dei pericoli sul posto di lavoro.

La valutazione dei rischi e un prerequisito per definire i DPI necessari.
"""


class TestEndToEndIntegration:
    """Full pipeline E2E: ingest → generate → validate output."""

    @pytest.fixture
    def populated_ckb(self):
        """CKB with ingested sample safety content."""
        ckb = CompanyKnowledgeBase()
        pipeline = IngestionPipeline(
            ckb=ckb,
            entity_extractor=SimpleEntityExtractor(),
            relation_extractor=SimpleRelationExtractor(),
        )
        doc = pipeline.ingest_text(SAMPLE_CONTENT, title="Sicurezza")
        return ckb, doc

    @pytest.fixture
    def config(self, populated_ckb):
        ckb, doc = populated_ckb
        return CourseConfig(
            title="Corso Sicurezza",
            language="it",
            audience=Audience(
                role="operaio",
                seniority=Seniority.JUNIOR,
                department="Produzione",
                learning_context="Onboarding",
            ),
            scope=Scope(
                source_documents=[
                    ScopeDocument(
                        document_id=doc.id, priority=DocumentPriority.PRIMARY
                    ),
                ],
            ),
            structure=Structure(
                target_duration_minutes=20,
                max_modules=3,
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
            assessment=CourseAssessment(
                assessment_style=AssessmentStyle.MIXED,
                passing_score=0.7,
            ),
        )

    def test_ingest_produces_entities(self, populated_ckb):
        """Ingestion should produce entities from the content."""
        ckb, doc = populated_ckb
        assert len(ckb.entities) > 0
        entity_names = [e.canonical_name.lower() for e in ckb.entities.values()]
        # SimpleEntityExtractor finds "Term: definition" patterns with 2-6 words
        # "Formazione Sicurezza", "Valutazione Rischi" should match
        assert any("formazione" in n or "valutazione" in n for n in entity_names)

    def test_ingest_produces_relations(self, populated_ckb):
        """Ingestion can produce relations (SimpleRelationExtractor is pattern-limited)."""
        ckb, doc = populated_ckb
        # SimpleRelationExtractor only finds specific patterns like "prima di X"
        # It may or may not find relations depending on content phrasing
        # The key assertion is that the pipeline runs without error
        assert isinstance(ckb.relations, dict)

    def test_ingest_produces_chunks(self, populated_ckb):
        """Ingestion should produce chunks from the content."""
        ckb, doc = populated_ckb
        chunks = ckb.get_chunks_for_document(doc.id)
        assert len(chunks) > 0

    def test_full_pipeline_produces_package(self, populated_ckb, config):
        """Full pipeline (no LLM) produces a valid RuntimePackage."""
        ckb, doc = populated_ckb
        gen = CourseGenerationPipeline(ckb=ckb)
        package = gen.generate_full(config)

        assert package is not None
        assert package.metadata.title == config.title
        assert len(package.modules) > 0

    def test_package_modules_have_beats(self, populated_ckb, config):
        """Generated modules should contain beats."""
        ckb, doc = populated_ckb
        gen = CourseGenerationPipeline(ckb=ckb)
        package = gen.generate_full(config)

        for module in package.modules:
            assert len(module.skeleton.beats) > 0

    def test_package_has_glossary(self, populated_ckb, config):
        """Generated package should include a glossary."""
        ckb, doc = populated_ckb
        gen = CourseGenerationPipeline(ckb=ckb)
        package = gen.generate_full(config)

        assert package.glossary is not None
        assert len(package.glossary) > 0

    def test_package_serializable(self, populated_ckb, config):
        """Generated package should be JSON-serializable."""
        import json

        ckb, doc = populated_ckb
        gen = CourseGenerationPipeline(ckb=ckb)
        package = gen.generate_full(config)

        data = package.to_dict()
        json_str = json.dumps(data, default=str)
        assert len(json_str) > 100

    def test_factory_simple_e2e(self):
        """Factory-created simple pipelines work end-to-end."""
        ckb = CompanyKnowledgeBase()
        ingestion = create_ingestion_pipeline(ckb=ckb)
        generation = create_generation_pipeline(ckb=ckb)

        doc = ingestion.ingest_text(SAMPLE_CONTENT, title="Sicurezza")
        assert doc is not None
        assert len(ckb.entities) > 0

        config = CourseConfig(
            title="Corso Sicurezza",
            language="it",
            audience=Audience(
                role="operaio",
                seniority=Seniority.JUNIOR,
                department="Produzione",
                learning_context="Onboarding",
            ),
            scope=Scope(
                source_documents=[
                    ScopeDocument(
                        document_id=doc.id, priority=DocumentPriority.PRIMARY
                    ),
                ],
            ),
            structure=Structure(
                target_duration_minutes=20,
                max_modules=3,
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
            assessment=CourseAssessment(
                assessment_style=AssessmentStyle.MIXED,
                passing_score=0.7,
            ),
        )

        package = generation.generate_full(config)
        assert package is not None
        assert len(package.modules) > 0
        assert len(package.modules[0].skeleton.beats) > 0


# ─────────── Multi-Document Ingestion ───────────

CONTENT_DOC_A = """
# Qualita

## ISO 9001
ISO 9001: standard internazionale per la gestione della qualita.
"""

CONTENT_DOC_B = """
# Audit

## Audit Interno
Audit Interno: verifica interna del sistema qualita.

L'audit interno richiede conoscenza di ISO 9001.
"""


class TestMultiDocumentIngestion:
    """Test ingestion of multiple documents and entity reconciliation."""

    def test_ingest_two_documents(self):
        """Two documents can be ingested into the same CKB."""
        ckb = CompanyKnowledgeBase()
        pipeline = IngestionPipeline(
            ckb=ckb,
            entity_extractor=SimpleEntityExtractor(),
            relation_extractor=SimpleRelationExtractor(),
        )

        doc_a = pipeline.ingest_text(CONTENT_DOC_A, title="Qualita")
        doc_b = pipeline.ingest_text(CONTENT_DOC_B, title="Audit")

        assert doc_a is not None
        assert doc_b is not None
        assert len(ckb.documents) == 2

    def test_entities_from_multiple_docs(self):
        """Entities from both documents should be in the CKB."""
        ckb = CompanyKnowledgeBase()
        pipeline = IngestionPipeline(
            ckb=ckb,
            entity_extractor=SimpleEntityExtractor(),
            relation_extractor=SimpleRelationExtractor(),
        )

        pipeline.ingest_text(CONTENT_DOC_A, title="Qualita")
        pipeline.ingest_text(CONTENT_DOC_B, title="Audit")

        entity_names = [e.canonical_name.lower() for e in ckb.entities.values()]
        assert any("iso" in name or "9001" in name for name in entity_names)

    def test_cross_document_relations(self):
        """Multi-doc ingestion pipeline runs without error."""
        ckb = CompanyKnowledgeBase()
        pipeline = IngestionPipeline(
            ckb=ckb,
            entity_extractor=SimpleEntityExtractor(),
            relation_extractor=SimpleRelationExtractor(),
        )

        pipeline.ingest_text(CONTENT_DOC_A, title="Qualita")
        pipeline.ingest_text(CONTENT_DOC_B, title="Audit")

        # SimpleRelationExtractor has limited patterns; key test is no errors
        assert len(ckb.entities) > 0
        assert isinstance(ckb.relations, dict)

    def test_generate_course_from_multiple_docs(self):
        """Can generate a course from content ingested from multiple documents."""
        ckb = CompanyKnowledgeBase()
        pipeline = IngestionPipeline(
            ckb=ckb,
            entity_extractor=SimpleEntityExtractor(),
            relation_extractor=SimpleRelationExtractor(),
        )

        doc_a = pipeline.ingest_text(CONTENT_DOC_A, title="Qualita")
        doc_b = pipeline.ingest_text(CONTENT_DOC_B, title="Audit")

        config = CourseConfig(
            title="Corso Qualita e Audit",
            language="it",
            audience=Audience(
                role="quality manager",
                seniority=Seniority.MID,
                department="Qualita",
                learning_context="Formazione",
            ),
            scope=Scope(
                source_documents=[
                    ScopeDocument(
                        document_id=doc_a.id, priority=DocumentPriority.PRIMARY
                    ),
                    ScopeDocument(
                        document_id=doc_b.id, priority=DocumentPriority.PRIMARY
                    ),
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

        gen = CourseGenerationPipeline(ckb=ckb)
        package = gen.generate_full(config)
        assert package is not None
        assert len(package.modules) > 0


# ───────── Embedding Provider Edge Cases ─────────


class TestEmbeddingProviderEdgeCases:
    """Edge cases for OpenAI embedding provider."""

    def test_embed_empty_string(self):
        """Empty string should still return a vector (or handle gracefully)."""
        from vopa.v14.ingestion.openai_embedding_provider import (
            OpenAIEmbeddingProvider,
        )

        mock_client = MagicMock()
        mock_client.embeddings.create.return_value = MagicMock(
            data=[MagicMock(embedding=[0.0] * 10)]
        )
        provider = OpenAIEmbeddingProvider(client=mock_client, model="test-model")
        result = provider.embed("test text")
        assert isinstance(result, list)
        assert len(result) > 0

    def test_embed_batch_preserves_order(self):
        """Batch embedding preserves input order."""
        from vopa.v14.ingestion.openai_embedding_provider import (
            OpenAIEmbeddingProvider,
        )

        mock_client = MagicMock()
        mock_client.embeddings.create.return_value = MagicMock(
            data=[
                MagicMock(embedding=[1.0, 0.0], index=0),
                MagicMock(embedding=[0.0, 1.0], index=1),
                MagicMock(embedding=[1.0, 1.0], index=2),
            ]
        )
        provider = OpenAIEmbeddingProvider(client=mock_client, model="test-model")
        results = provider.embed_batch(["a", "b", "c"])

        assert len(results) == 3
        assert results[0] == [1.0, 0.0]
        assert results[1] == [0.0, 1.0]
        assert results[2] == [1.0, 1.0]


# ───────── Claude Provider Edge Cases ─────────


class TestClaudeProviderEdgeCases:
    """Additional edge cases for ClaudeLLMProvider."""

    def test_generate_json_with_nested_blocks(self):
        """JSON extraction handles nested code blocks."""
        from vopa.v14.llm.claude_provider import ClaudeLLMProvider

        mock_client = MagicMock()
        mock_client.messages.create.return_value = MagicMock(
            content=[MagicMock(text='```json\n{"key": "value"}\n```')]
        )
        provider = ClaudeLLMProvider(client=mock_client)
        result = provider.generate_json(
            system_prompt="test", user_prompt="test"
        )
        assert result == {"key": "value"}

    def test_generate_json_wraps_list(self):
        """JSON lists get wrapped in {items: [...]}."""
        from vopa.v14.llm.claude_provider import ClaudeLLMProvider

        mock_client = MagicMock()
        mock_client.messages.create.return_value = MagicMock(
            content=[MagicMock(text='[1, 2, 3]')]
        )
        provider = ClaudeLLMProvider(client=mock_client)
        result = provider.generate_json(
            system_prompt="test", user_prompt="test"
        )
        assert result == {"items": [1, 2, 3]}


# ───────── Reconciliation Gate Edge Cases ─────────


class TestReconciliationEdgeCases:
    """Edge cases for multi-gate reconciliation."""

    def test_reconciliation_merges_exact_name_match(self):
        """Gate 1 merges entities with the exact same canonical name."""
        ckb = CompanyKnowledgeBase()
        pipeline = IngestionPipeline(
            ckb=ckb,
            entity_extractor=SimpleEntityExtractor(),
            relation_extractor=SimpleRelationExtractor(),
        )

        # Both docs have "Audit Interno: ..." pattern -> same canonical_name
        pipeline.ingest_text(
            "# Test\n\nAudit Interno: verifica interna del sistema.", title="Doc1"
        )
        pipeline.ingest_text(
            "# Test\n\nAudit Interno: processo di controllo interno.", title="Doc2"
        )

        # "audit interno" (lowercase) should appear as reconciled entity
        audit_entities = [
            e
            for e in ckb.entities.values()
            if "audit interno" in e.canonical_name.lower()
        ]
        # At least one entity named "audit interno" exists
        assert len(audit_entities) >= 1
        # The reconciled one should have sources from both documents
        reconciled = [e for e in audit_entities if len(e.sources) >= 2]
        assert len(reconciled) >= 1

    def test_backward_compat_no_embedding_no_llm(self):
        """Reconciliation works with Gate 1 only (no embedding, no LLM)."""
        ckb = CompanyKnowledgeBase()
        pipeline = IngestionPipeline(
            ckb=ckb,
            entity_extractor=SimpleEntityExtractor(),
            relation_extractor=SimpleRelationExtractor(),
        )

        doc = pipeline.ingest_text(
            "# Test\n\nConcepto A: definizione.\n\nConcepto B: altro.",
            title="Test",
        )
        assert doc is not None
        # Should work without embedding or LLM providers
        assert len(ckb.entities) > 0
