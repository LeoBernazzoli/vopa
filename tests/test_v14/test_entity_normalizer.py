"""Tests for entity normalizer — deduplication, scoring, schema selection, valorization."""

import json
import logging
from pathlib import Path

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.ingestion.entity_normalizer import (
    EntityNormalizer,
    EntitySchema,
    NormalizedEntity,
)
from vopa.v14.ingestion.pipeline import (
    IngestionPipeline,
    SimpleEntityExtractor,
    SimpleRelationExtractor,
)
from vopa.v14.models.config import CourseConfig, Scope

FIXTURES_DIR = Path(__file__).parent / "fixtures"


# === Helpers ===


def _make_entity(
    name: str,
    entity_type: str = "concept",
    definition: str = "A test definition for this entity",
    confidence: float = 0.8,
    aliases: list[str] | None = None,
) -> dict:
    return {
        "canonical_name": name,
        "entity_type": entity_type,
        "definition": definition,
        "aliases": aliases or [],
        "confidence": confidence,
    }


# === Phase A: Deduplication Tests ===


class TestDeduplicateExact:
    """Exact match deduplication (case-insensitive)."""

    def test_same_name_different_sections(self):
        normalizer = EntityNormalizer()
        section_entities = [
            ([_make_entity("Sistema HACCP")], 0),
            ([_make_entity("Sistema HACCP")], 2),
        ]
        schema = normalizer.normalize(section_entities, total_sections=4)
        assert len(schema.entities) == 1
        assert schema.entities[0].canonical_name == "Sistema HACCP"
        assert set(schema.entities[0].occurrences) == {0, 2}

    def test_case_insensitive_match(self):
        normalizer = EntityNormalizer()
        section_entities = [
            ([_make_entity("sistema haccp")], 0),
            ([_make_entity("Sistema HACCP")], 1),
        ]
        schema = normalizer.normalize(section_entities, total_sections=3)
        assert len(schema.entities) == 1
        # Both same length, first is kept
        assert schema.entities[0].canonical_name.lower() == "sistema haccp"
        assert set(schema.entities[0].occurrences) == {0, 1}


class TestDeduplicateSubstring:
    """Substring match deduplication."""

    def test_short_contained_in_long(self):
        normalizer = EntityNormalizer()
        section_entities = [
            ([_make_entity("Francesco")], 0),
            ([_make_entity("San Francesco")], 1),
        ]
        schema = normalizer.normalize(section_entities, total_sections=3)
        assert len(schema.entities) == 1
        # Longer name is canonical
        assert schema.entities[0].canonical_name == "San Francesco"
        assert "Francesco" in schema.entities[0].aliases

    def test_no_false_positive_short_names(self):
        """Names shorter than 4 chars should not trigger substring match."""
        normalizer = EntityNormalizer()
        section_entities = [
            ([_make_entity("ISO")], 0),
            ([_make_entity("ISO 9001")], 1),
        ]
        schema = normalizer.normalize(section_entities, total_sections=3)
        # "ISO" is only 3 chars, should not substring-match
        assert len(schema.entities) == 2


class TestDeduplicateFuzzy:
    """Fuzzy match deduplication (SequenceMatcher)."""

    def test_similar_names_merge(self):
        normalizer = EntityNormalizer(fuzzy_threshold=0.85)
        section_entities = [
            ([_make_entity("innovazione linguistica")], 0),
            ([_make_entity("innovazioni linguistiche")], 1),
        ]
        schema = normalizer.normalize(section_entities, total_sections=3)
        assert len(schema.entities) == 1

    def test_dissimilar_names_no_merge(self):
        normalizer = EntityNormalizer(fuzzy_threshold=0.85)
        section_entities = [
            ([_make_entity("sicurezza alimentare")], 0),
            ([_make_entity("qualità prodotto")], 1),
        ]
        schema = normalizer.normalize(section_entities, total_sections=3)
        assert len(schema.entities) == 2


class TestDeduplicateDefinitionMerge:
    """Longer definition is kept during merge."""

    def test_keeps_longer_definition(self):
        normalizer = EntityNormalizer()
        short_def = "Breve"
        long_def = "Una definizione molto più lunga e dettagliata del concetto"
        section_entities = [
            ([_make_entity("Concetto X", definition=short_def)], 0),
            ([_make_entity("Concetto X", definition=long_def)], 1),
        ]
        schema = normalizer.normalize(section_entities, total_sections=3)
        assert len(schema.entities) == 1
        assert schema.entities[0].definition == long_def


# === Phase A: Scoring Tests ===


class TestScoring:
    """Entity scoring: frequency + distribution + type."""

    def test_frequency_higher_score(self):
        """Entity appearing in 5 sections > entity in 1 section."""
        normalizer = EntityNormalizer()
        entities_5 = _make_entity("Frequente", entity_type="concept")
        entities_1 = _make_entity("Raro", entity_type="concept")
        section_entities = [
            ([entities_5], 0),
            ([entities_5.copy()], 1),
            ([entities_5.copy()], 2),
            ([entities_5.copy()], 3),
            ([entities_5.copy()], 4),
            ([entities_1], 5),
        ]
        schema = normalizer.normalize(section_entities, total_sections=10)
        scores = {e.canonical_name: e.score for e in schema.entities}
        assert scores["Frequente"] > scores["Raro"]

    def test_distribution_sparse_higher(self):
        """Entity spread across document > entity concentrated."""
        normalizer = EntityNormalizer()
        section_entities = [
            ([_make_entity("Sparsa", entity_type="concept")], 0),
            ([_make_entity("Sparsa", entity_type="concept")], 9),
            ([_make_entity("Concentrata", entity_type="concept")], 4),
            ([_make_entity("Concentrata", entity_type="concept")], 5),
        ]
        schema = normalizer.normalize(section_entities, total_sections=10)
        scores = {e.canonical_name: e.score for e in schema.entities}
        assert scores["Sparsa"] > scores["Concentrata"]

    def test_type_weight_procedure_higher(self):
        """Procedure type should score higher than reference type."""
        normalizer = EntityNormalizer()
        section_entities = [
            ([_make_entity("Proc A", entity_type="procedure")], 0),
            ([_make_entity("Ref B", entity_type="reference")], 0),
        ]
        schema = normalizer.normalize(section_entities, total_sections=1)
        scores = {e.canonical_name: e.score for e in schema.entities}
        assert scores["Proc A"] > scores["Ref B"]


# === Phase A: Selection Tests ===


class TestSelection:
    """Top-K selection with diversity constraint."""

    def test_top_k_limits(self):
        """50 entities → 30 in schema."""
        normalizer = EntityNormalizer(top_k=30)
        section_entities = [([_make_entity(f"Entità {i}") for i in range(50)], 0)]
        schema = normalizer.normalize(section_entities, total_sections=1)
        assert len(schema.entities) <= 30

    def test_min_occurrences_filter(self):
        """With threshold 2, single-occurrence entities filtered."""
        normalizer = EntityNormalizer(min_occurrences=2)
        section_entities = [
            ([_make_entity("Singola")], 0),
            ([_make_entity("Doppia")], 0),
            ([_make_entity("Doppia")], 1),
        ]
        schema = normalizer.normalize(section_entities, total_sections=3)
        names = [e.canonical_name for e in schema.entities]
        assert "Doppia" in names
        assert "Singola" not in names

    def test_type_diversity_enforced(self):
        """Schema must contain at least 2 entity types."""
        normalizer = EntityNormalizer(top_k=5)
        # All same type
        section_entities = [
            ([_make_entity(f"Concetto {i}", entity_type="concept") for i in range(5)], 0),
            ([_make_entity("Procedura X", entity_type="procedure")], 0),
        ]
        schema = normalizer.normalize(section_entities, total_sections=1)
        types = {e.entity_type for e in schema.entities}
        assert len(types) >= 2

    def test_single_section_all_entities(self):
        """One section → all entities in schema (up to top_k)."""
        normalizer = EntityNormalizer()
        section_entities = [([_make_entity(f"E{i}") for i in range(5)], 0)]
        schema = normalizer.normalize(section_entities, total_sections=1)
        assert len(schema.entities) == 5

    def test_empty_entities(self):
        """No entities → empty schema."""
        normalizer = EntityNormalizer()
        schema = normalizer.normalize([], total_sections=3)
        assert len(schema.entities) == 0


# === Phase B: Valorization Tests ===


class TestValorizationFallback:
    """Fallback valorization (no LLM) — substring matching."""

    def test_finds_schema_entities_in_text(self):
        normalizer = EntityNormalizer()
        schema = EntitySchema(
            entities=[
                NormalizedEntity(
                    canonical_name="Sistema HACCP",
                    definition="sistema di analisi",
                    entity_type="concept",
                ),
                NormalizedEntity(
                    canonical_name="Punto Critico CCP",
                    definition="punto di controllo",
                    entity_type="procedure",
                ),
            ],
            total_sections=2,
        )
        sections = [
            {
                "content": "Il Sistema HACCP è fondamentale per la sicurezza alimentare.",
                "heading": "Sezione 1",
                "page": 1,
            },
            {
                "content": "Il Punto Critico CCP viene identificato tramite analisi.",
                "heading": "Sezione 2",
                "page": 2,
            },
        ]
        enriched = normalizer.valorize(schema, sections, llm=None)
        names = [e["canonical_name"] for e in enriched]
        assert "Sistema HACCP" in names
        assert "Punto Critico CCP" in names

    def test_no_extra_entities_outside_schema(self):
        """Valorization should not produce entities outside the schema."""
        normalizer = EntityNormalizer()
        schema = EntitySchema(
            entities=[
                NormalizedEntity(
                    canonical_name="Concetto A",
                    definition="test",
                    entity_type="concept",
                ),
            ],
            total_sections=1,
        )
        sections = [
            {"content": "Concetto A e Concetto B sono importanti.", "heading": "Test", "page": 1},
        ]
        enriched = normalizer.valorize(schema, sections, llm=None)
        names = [e["canonical_name"] for e in enriched]
        assert "Concetto A" in names
        # Concetto B is NOT in schema, should not appear
        assert "Concetto B" not in names

    def test_merge_definitions_from_sections(self):
        """Same entity from 3 sections → combined definition."""
        normalizer = EntityNormalizer()
        schema = EntitySchema(
            entities=[
                NormalizedEntity(
                    canonical_name="Qualità",
                    definition="gestione qualità",
                    entity_type="concept",
                    aliases=["qualità"],
                ),
            ],
            total_sections=3,
        )
        sections = [
            {"content": "La Qualità è un processo continuo.", "heading": "S1", "page": 1},
            {"content": "La Qualità richiede monitoraggio costante.", "heading": "S2", "page": 2},
            {"content": "La Qualità si misura con KPI.", "heading": "S3", "page": 3},
        ]
        enriched = normalizer.valorize(schema, sections, llm=None)
        assert len(enriched) == 1
        # Definition should mention the original definition since fallback
        # returns the entity's own definition for each section match
        assert enriched[0]["definition"] == "gestione qualità"

    def test_entity_not_in_text_still_in_output(self):
        """Entity not found in any section still appears in output with original definition."""
        normalizer = EntityNormalizer()
        schema = EntitySchema(
            entities=[
                NormalizedEntity(
                    canonical_name="Concetto Assente",
                    definition="non presente nel testo",
                    entity_type="concept",
                ),
            ],
            total_sections=1,
        )
        sections = [
            {"content": "Testo che non menziona il concetto.", "heading": "S1", "page": 1},
        ]
        enriched = normalizer.valorize(schema, sections, llm=None)
        assert len(enriched) == 1
        assert enriched[0]["canonical_name"] == "Concetto Assente"
        assert enriched[0]["definition"] == "non presente nel testo"

    def test_empty_sections(self):
        """Empty sections handled gracefully."""
        normalizer = EntityNormalizer()
        schema = EntitySchema(
            entities=[
                NormalizedEntity(
                    canonical_name="Test",
                    definition="test def",
                    entity_type="concept",
                ),
            ],
            total_sections=0,
        )
        enriched = normalizer.valorize(schema, [], llm=None)
        assert len(enriched) == 1

    def test_empty_schema(self):
        """Empty schema → empty result."""
        normalizer = EntityNormalizer()
        schema = EntitySchema(total_sections=1)
        enriched = normalizer.valorize(schema, [{"content": "text"}], llm=None)
        assert len(enriched) == 0


class TestValorizationLLM:
    """LLM-based valorization with mocked LLM."""

    def test_llm_valorization_parses_json(self):
        normalizer = EntityNormalizer()
        schema = EntitySchema(
            entities=[
                NormalizedEntity(
                    canonical_name="HACCP",
                    definition="hazard analysis",
                    entity_type="concept",
                ),
            ],
            total_sections=1,
        )

        class MockLLM:
            def generate(self, **kwargs):
                return json.dumps(
                    [
                        {
                            "schema_name": "HACCP",
                            "definition": "Sistema di analisi dei pericoli alimentari",
                            "evidence": "Il sistema HACCP garantisce...",
                            "relevance": "alta",
                        }
                    ]
                )

        import json

        sections = [
            {"content": "Il sistema HACCP garantisce la sicurezza.", "heading": "S1", "page": 1},
        ]
        enriched = normalizer.valorize(schema, sections, llm=MockLLM())
        assert len(enriched) == 1
        assert "analisi dei pericoli" in enriched[0]["definition"]

    def test_llm_filters_out_of_schema_entities(self):
        normalizer = EntityNormalizer()
        schema = EntitySchema(
            entities=[
                NormalizedEntity(
                    canonical_name="HACCP",
                    definition="hazard analysis",
                    entity_type="concept",
                ),
            ],
            total_sections=1,
        )

        class MockLLM:
            def generate(self, **kwargs):
                return json.dumps(
                    [
                        {
                            "schema_name": "HACCP",
                            "definition": "def1",
                            "evidence": "e1",
                            "relevance": "alta",
                        },
                        {
                            "schema_name": "NOT IN SCHEMA",
                            "definition": "def2",
                            "evidence": "e2",
                            "relevance": "alta",
                        },
                    ]
                )

        import json

        sections = [{"content": "text", "heading": "S1", "page": 1}]
        enriched = normalizer.valorize(schema, sections, llm=MockLLM())
        names = [e["canonical_name"] for e in enriched]
        assert "HACCP" in names
        assert "NOT IN SCHEMA" not in names

    def test_llm_failure_falls_back(self):
        normalizer = EntityNormalizer()
        schema = EntitySchema(
            entities=[
                NormalizedEntity(
                    canonical_name="Sistema HACCP",
                    definition="original def",
                    entity_type="concept",
                ),
            ],
            total_sections=1,
        )

        class FailingLLM:
            def generate(self, **kwargs):
                raise RuntimeError("LLM unavailable")

        sections = [
            {"content": "Il Sistema HACCP è importante.", "heading": "S1", "page": 1},
        ]
        enriched = normalizer.valorize(schema, sections, llm=FailingLLM())
        assert len(enriched) == 1
        assert enriched[0]["canonical_name"] == "Sistema HACCP"


# === Full Flow E2E ===


class TestNormalizerE2E:
    """End-to-end normalization tests."""

    def test_full_flow_haccp(self):
        """Simulate multi-section HACCP document."""
        normalizer = EntityNormalizer(top_k=5)
        section_entities = [
            # Section 0: HACCP intro
            (
                [
                    _make_entity("Sistema HACCP", "concept", "analisi pericoli alimentari"),
                    _make_entity("Punto Critico CCP", "procedure", "punto di controllo"),
                ],
                0,
            ),
            # Section 1: monitoring
            (
                [
                    _make_entity("Sistema HACCP", "concept", "gestione sicurezza"),
                    _make_entity("Procedura Monitoraggio", "procedure", "osservazione programmata"),
                ],
                1,
            ),
            # Section 2: DPI
            (
                [
                    _make_entity("Dispositivi DPI", "tool", "protezione individuale"),
                    _make_entity("Sistema HACCP", "concept", "framework sicurezza"),
                ],
                2,
            ),
        ]
        schema = normalizer.normalize(section_entities, total_sections=3)
        assert len(schema.entities) <= 5

        # HACCP appears in all 3 sections → should be top entity
        haccp = next((e for e in schema.entities if e.canonical_name == "Sistema HACCP"), None)
        assert haccp is not None
        assert len(haccp.occurrences) == 3

        # Valorize with fallback
        sections = [
            {"content": "Il Sistema HACCP analizza i pericoli.", "heading": "S1", "page": 1},
            {"content": "Il Punto Critico CCP è essenziale.", "heading": "S2", "page": 2},
        ]
        enriched = normalizer.valorize(schema, sections, llm=None)
        assert len(enriched) == len(schema.entities)
        # All entities should be in schema
        enriched_names = {e["canonical_name"] for e in enriched}
        schema_names = {e.canonical_name for e in schema.entities}
        assert enriched_names == schema_names

    def test_normalize_disabled_returns_empty_schema(self):
        """When no entities provided, schema is empty."""
        normalizer = EntityNormalizer()
        schema = normalizer.normalize([], total_sections=5)
        assert len(schema.entities) == 0

    def test_backward_compat_entities_format(self):
        """Enriched entities have correct dict format for CKB reconciliation."""
        normalizer = EntityNormalizer()
        section_entities = [
            ([_make_entity("Test Entity", "concept", "test definition")], 0),
        ]
        schema = normalizer.normalize(section_entities, total_sections=1)
        enriched = normalizer.valorize(schema, [{"content": "Test Entity here"}], llm=None)

        assert len(enriched) == 1
        e = enriched[0]
        assert "canonical_name" in e
        assert "entity_type" in e
        assert "definition" in e
        assert "aliases" in e
        assert "confidence" in e


# === Phase C: Pipeline Integration Tests ===


class TestPipelineIntegration:
    """Test normalization wired into IngestionPipeline."""

    def test_pipeline_with_normalize_true(self):
        """Pipeline with normalize=True produces valid CKB."""
        ckb = CompanyKnowledgeBase()
        pipeline = IngestionPipeline(
            ckb=ckb,
            entity_extractor=SimpleEntityExtractor(),
            relation_extractor=SimpleRelationExtractor(),
            normalize_entities=True,
            top_k_entities=10,
        )
        text = (FIXTURES_DIR / "doc_haccp.md").read_text(encoding="utf-8")
        pipeline.ingest_text(text, title="HACCP Test")
        assert len(ckb.entities) > 0
        assert len(ckb.chunks) > 0

    def test_pipeline_with_normalize_false(self):
        """Pipeline with normalize=False behaves like V15.1."""
        ckb = CompanyKnowledgeBase()
        pipeline = IngestionPipeline(
            ckb=ckb,
            entity_extractor=SimpleEntityExtractor(),
            relation_extractor=SimpleRelationExtractor(),
            normalize_entities=False,
        )
        text = (FIXTURES_DIR / "doc_haccp.md").read_text(encoding="utf-8")
        pipeline.ingest_text(text, title="HACCP Test")
        assert len(ckb.entities) > 0
        assert len(ckb.chunks) > 0

    def test_normalize_default_off(self):
        """Default pipeline has normalize_entities=False (backward compat)."""
        ckb = CompanyKnowledgeBase()
        pipeline = IngestionPipeline(
            ckb=ckb,
            entity_extractor=SimpleEntityExtractor(),
            relation_extractor=SimpleRelationExtractor(),
        )
        assert pipeline.normalize_entities is False

    def test_normalize_vs_no_normalize_same_baseline(self):
        """Both modes produce a valid CKB with entities."""
        for normalize in [True, False]:
            ckb = CompanyKnowledgeBase()
            pipeline = IngestionPipeline(
                ckb=ckb,
                entity_extractor=SimpleEntityExtractor(),
                relation_extractor=SimpleRelationExtractor(),
                normalize_entities=normalize,
            )
            text = (FIXTURES_DIR / "doc_haccp.md").read_text(encoding="utf-8")
            pipeline.ingest_text(text, title="HACCP")
            assert len(ckb.entities) > 0, f"normalize={normalize} produced 0 entities"

    def test_normalize_ckb_coherent(self):
        """After normalization, CKB entities are findable by name."""
        ckb = CompanyKnowledgeBase()
        pipeline = IngestionPipeline(
            ckb=ckb,
            entity_extractor=SimpleEntityExtractor(),
            relation_extractor=SimpleRelationExtractor(),
            normalize_entities=True,
        )
        text = (FIXTURES_DIR / "doc_haccp.md").read_text(encoding="utf-8")
        pipeline.ingest_text(text, title="HACCP")
        for entity in ckb.entities.values():
            found = ckb.find_entity_by_name(entity.canonical_name)
            assert found is not None, f"Entity {entity.canonical_name} not findable"


# === Phase D: LLM-based Conceptual Selection Tests ===


def _make_mock_llm(selected_names, rationale="Test rationale"):
    """Create a mock LLM that returns a schema_selection response."""

    class MockSelectionLLM:
        def generate(self, **kwargs):
            return json.dumps(
                {
                    "selected_entities": [
                        {"name": n, "reason": "Fondamentale per il corso"} for n in selected_names
                    ],
                    "rationale": rationale,
                }
            )

    return MockSelectionLLM()


class TestLLMSelection:
    """LLM-based conceptual entity selection."""

    def test_llm_selection_produces_schema(self):
        """Mock LLM returns valid JSON → schema created with correct entities."""
        llm = _make_mock_llm(["Sistema HACCP", "Punto Critico CCP"])
        normalizer = EntityNormalizer(top_k=30, min_entities=1, llm=llm)
        section_entities = [
            (
                [
                    _make_entity("Sistema HACCP", "concept"),
                    _make_entity("Punto Critico CCP", "procedure"),
                    _make_entity("Dispositivi DPI", "tool"),
                ],
                0,
            ),
        ]
        schema = normalizer.normalize(section_entities, total_sections=1)
        assert schema.selection_method == "llm"
        names = [e.canonical_name for e in schema.entities]
        assert "Sistema HACCP" in names
        assert "Punto Critico CCP" in names
        assert "Dispositivi DPI" not in names

    def test_llm_selection_respects_max_entities(self):
        """LLM selects 50 entities but top_k=5 → truncated to 5."""
        all_names = [f"Entità {i}" for i in range(50)]
        llm = _make_mock_llm(all_names)
        normalizer = EntityNormalizer(top_k=5, min_entities=1, llm=llm)
        section_entities = [([_make_entity(f"Entità {i}") for i in range(50)], 0)]
        schema = normalizer.normalize(section_entities, total_sections=1)
        assert len(schema.entities) <= 5

    def test_llm_selection_respects_min_entities(self):
        """LLM selects 3 but min_entities=10 → padded to 10."""
        llm = _make_mock_llm(["E0", "E1", "E2"])
        normalizer = EntityNormalizer(top_k=30, min_entities=10, llm=llm)
        section_entities = [([_make_entity(f"E{i}") for i in range(20)], 0)]
        schema = normalizer.normalize(section_entities, total_sections=1)
        assert len(schema.entities) >= 10
        # LLM's selections should be first
        assert schema.entities[0].canonical_name == "E0"
        assert schema.entities[1].canonical_name == "E1"
        assert schema.entities[2].canonical_name == "E2"

    def test_llm_failure_falls_back_to_scoring(self):
        """LLM raises exception → schema still produced via fallback."""

        class FailingLLM:
            def generate(self, **kwargs):
                raise RuntimeError("LLM unavailable")

        normalizer = EntityNormalizer(top_k=30, min_entities=1, llm=FailingLLM())
        section_entities = [
            ([_make_entity("Sistema HACCP"), _make_entity("Punto Critico CCP")], 0),
        ]
        schema = normalizer.normalize(section_entities, total_sections=1)
        assert schema.selection_method == "fallback"
        assert len(schema.entities) == 2

    def test_fallback_logged(self, caplog):
        """Fallback produces warning log."""

        class FailingLLM:
            def generate(self, **kwargs):
                raise RuntimeError("timeout")

        normalizer = EntityNormalizer(top_k=30, min_entities=1, llm=FailingLLM())
        section_entities = [
            ([_make_entity("Test")], 0),
        ]
        with caplog.at_level(logging.WARNING):
            normalizer.normalize(section_entities, total_sections=1)
        assert any("LLM selection failed" in msg for msg in caplog.messages)

    def test_max_entities_from_config(self):
        """EntityNormalizer(top_k=25) → schema respects this limit."""
        all_names = [f"E{i}" for i in range(30)]
        llm = _make_mock_llm(all_names)
        normalizer = EntityNormalizer(top_k=25, min_entities=1, llm=llm)
        section_entities = [([_make_entity(f"E{i}") for i in range(30)], 0)]
        schema = normalizer.normalize(section_entities, total_sections=1)
        assert len(schema.entities) <= 25

    def test_max_entities_default_30(self):
        """Default EntityNormalizer → top_k=30."""
        normalizer = EntityNormalizer()
        assert normalizer.top_k == 30

    def test_config_include_topics_in_prompt(self):
        """CourseConfig with include_topics → objectives string contains the topic."""
        normalizer = EntityNormalizer()
        config = CourseConfig(scope=Scope(include_topics=["sicurezza alimentare"]))
        objectives = normalizer._build_course_objectives(config)
        assert "sicurezza alimentare" in objectives

    def test_config_exclude_topics_in_prompt(self):
        """CourseConfig with exclude_topics → objectives string contains exclusion."""
        normalizer = EntityNormalizer()
        config = CourseConfig(scope=Scope(exclude_topics=["marketing"]))
        objectives = normalizer._build_course_objectives(config)
        assert "marketing" in objectives
        assert "escludere" in objectives.lower()

    def test_config_absent_generic_selection(self):
        """config=None → generic objectives, no error."""
        normalizer = EntityNormalizer()
        objectives = normalizer._build_course_objectives(None)
        assert "generico" in objectives.lower()

    def test_schema_type_diversity(self):
        """LLM selects entities of at least 2 types."""
        llm = _make_mock_llm(["Concetto A", "Procedura B"])
        normalizer = EntityNormalizer(top_k=30, min_entities=1, llm=llm)
        section_entities = [
            (
                [
                    _make_entity("Concetto A", "concept"),
                    _make_entity("Procedura B", "procedure"),
                ],
                0,
            ),
        ]
        schema = normalizer.normalize(section_entities, total_sections=1)
        types = {e.entity_type for e in schema.entities}
        assert len(types) >= 2

    def test_rare_entity_can_be_selected(self):
        """Entity with 1 occurrence included in LLM selection."""
        llm = _make_mock_llm(["Senato romano"])
        normalizer = EntityNormalizer(top_k=30, min_entities=1, llm=llm)
        section_entities = [
            ([_make_entity("Roma")], 0),
            ([_make_entity("Roma")], 1),
            ([_make_entity("Roma")], 2),
            ([_make_entity("Senato romano")], 0),
        ]
        schema = normalizer.normalize(section_entities, total_sections=3)
        names = [e.canonical_name for e in schema.entities]
        assert "Senato romano" in names
        # Roma NOT selected despite 3 occurrences
        assert "Roma" not in names

    def test_frequent_entity_can_be_excluded(self):
        """Entity with many occurrences NOT in LLM selection → excluded."""
        llm = _make_mock_llm(["Concetto raro"])
        normalizer = EntityNormalizer(top_k=30, min_entities=1, llm=llm)
        section_entities = [([_make_entity("Concetto frequente")], i) for i in range(10)] + [
            ([_make_entity("Concetto raro")], 0),
        ]
        schema = normalizer.normalize(section_entities, total_sections=10)
        names = [e.canonical_name for e in schema.entities]
        assert "Concetto raro" in names
        assert "Concetto frequente" not in names

    def test_roundtrip_pipeline_with_llm_selection(self):
        """Pipeline with normalize=True + mock LLM → CKB coherent."""
        llm = _make_mock_llm(
            [
                "Sistema di Gestione HACCP",
                "Analisi dei rischi",
                "Monitoraggio CCP",
            ]
        )
        ckb = CompanyKnowledgeBase()
        pipeline = IngestionPipeline(
            ckb=ckb,
            entity_extractor=SimpleEntityExtractor(),
            relation_extractor=SimpleRelationExtractor(),
            normalize_entities=True,
            top_k_entities=10,
            min_entities=1,
            llm=llm,
        )
        text = (FIXTURES_DIR / "doc_haccp.md").read_text(encoding="utf-8")
        pipeline.ingest_text(text, title="HACCP LLM")
        assert len(ckb.entities) > 0
        assert len(ckb.chunks) > 0

    def test_llm_selection_with_fuzzy_name_matching(self):
        """LLM returns slightly different name → fuzzy match finds it."""
        # LLM says "Letteratura italiana medievale" but entity is "letteratura medievale"
        llm = _make_mock_llm(["Letteratura italiana medievale"])
        normalizer = EntityNormalizer(top_k=30, min_entities=1, llm=llm)
        section_entities = [
            ([_make_entity("letteratura medievale", "concept")], 0),
        ]
        schema = normalizer.normalize(section_entities, total_sections=1)
        # Should match via substring (both >= 4 chars, one contains the other)
        assert len(schema.entities) == 1
        assert schema.entities[0].canonical_name == "letteratura medievale"


# === Phase E: Definition Consolidation Tests ===


class TestDefinitionConsolidation:
    """Tests for _consolidate_definition — picks longest variant, truncates."""

    def test_consolidate_picks_longest(self):
        """5 pipe-separated variants → selects the longest single one."""
        normalizer = EntityNormalizer()
        defs = (
            "breve | media definizione qui | "
            "la definizione più lunga e dettagliata del concetto spiegato bene | "
            "altra def | corta"
        )
        result = normalizer._consolidate_definition(defs)
        assert result == "la definizione più lunga e dettagliata del concetto spiegato bene"

    def test_consolidate_truncates_to_500(self):
        """Definition > 500 chars → truncated with ellipsis."""
        normalizer = EntityNormalizer()
        long_def = "A" * 600
        result = normalizer._consolidate_definition(long_def)
        assert len(result) == 500
        assert result.endswith("...")

    def test_consolidate_single_def_passthrough(self):
        """No pipe separator → returned as-is."""
        normalizer = EntityNormalizer()
        single = "Una definizione singola senza pipe"
        result = normalizer._consolidate_definition(single)
        assert result == single

    def test_consolidation_applied_in_valorization(self):
        """After valorization, definitions should be consolidated (no pipes)."""
        normalizer = EntityNormalizer()
        schema = EntitySchema(
            entities=[
                NormalizedEntity(
                    canonical_name="Qualità Totale",
                    definition="gestione qualità",
                    entity_type="concept",
                    aliases=["qualità totale"],
                ),
            ],
            total_sections=3,
        )
        sections = [
            {"content": "La Qualità Totale è un processo.", "heading": "S1", "page": 1},
            {"content": "La Qualità Totale richiede monitoraggio.", "heading": "S2", "page": 2},
            {"content": "La Qualità Totale si misura.", "heading": "S3", "page": 3},
        ]
        enriched = normalizer.valorize(schema, sections, llm=None)
        assert len(enriched) == 1
        # After consolidation, definition should NOT contain " | "
        assert " | " not in enriched[0]["definition"]


# === Phase F: Relation Pruning Tests ===


class TestRelationPruning:
    """Tests for _prune_relations — dedup + cap per entity."""

    def test_prune_dedup_same_pair(self):
        """3 relations same pair → 1 (highest confidence kept)."""
        from vopa.v14.models.ckb import Entity, Relation
        from vopa.v14.models.enums import RelationType

        ckb = CompanyKnowledgeBase()
        e1 = Entity(canonical_name="A", entity_type="concept")
        e2 = Entity(canonical_name="B", entity_type="concept")
        ckb.entities[e1.id] = e1
        ckb.entities[e2.id] = e2

        # Add 3 relations for same pair with different confidences
        for conf in [0.3, 0.9, 0.5]:
            rel = Relation(
                source_entity_id=e1.id,
                target_entity_id=e2.id,
                relation_type=RelationType.RELATED_TO,
                confidence=conf,
            )
            ckb.relations[rel.id] = rel

        pipeline = IngestionPipeline(
            ckb=ckb,
            normalize_entities=True,
            max_relations_per_entity=10,
        )
        assert len(ckb.relations) == 3
        pipeline._prune_relations()
        assert len(ckb.relations) == 1
        # Kept the highest confidence
        remaining = list(ckb.relations.values())[0]
        assert remaining.confidence == 0.9

    def test_prune_cap_per_entity(self):
        """Entity with 15 relations, cap=7 → max 7 relations."""
        from vopa.v14.models.ckb import Entity, Relation
        from vopa.v14.models.enums import RelationType

        ckb = CompanyKnowledgeBase()
        center = Entity(canonical_name="Center", entity_type="concept")
        ckb.entities[center.id] = center

        others = []
        for i in range(15):
            e = Entity(canonical_name=f"Other {i}", entity_type="concept")
            ckb.entities[e.id] = e
            others.append(e)

        for i, other in enumerate(others):
            rel = Relation(
                source_entity_id=center.id,
                target_entity_id=other.id,
                relation_type=RelationType.RELATED_TO,
                confidence=0.1 + i * 0.05,
            )
            ckb.relations[rel.id] = rel

        pipeline = IngestionPipeline(
            ckb=ckb,
            normalize_entities=True,
            max_relations_per_entity=7,
        )
        pipeline._prune_relations()
        # Center should have at most 7 relations
        center_rels = [
            r
            for r in ckb.relations.values()
            if r.source_entity_id == center.id or r.target_entity_id == center.id
        ]
        assert len(center_rels) <= 7

    def test_prune_preserves_high_confidence(self):
        """Top-confidence relations always preserved."""
        from vopa.v14.models.ckb import Entity, Relation
        from vopa.v14.models.enums import RelationType

        ckb = CompanyKnowledgeBase()
        center = Entity(canonical_name="Hub", entity_type="concept")
        ckb.entities[center.id] = center

        high_conf_rel = None
        for i in range(10):
            e = Entity(canonical_name=f"Spoke {i}", entity_type="concept")
            ckb.entities[e.id] = e
            conf = 1.0 if i == 0 else 0.1
            rel = Relation(
                source_entity_id=center.id,
                target_entity_id=e.id,
                relation_type=RelationType.RELATED_TO,
                confidence=conf,
            )
            ckb.relations[rel.id] = rel
            if i == 0:
                high_conf_rel = rel

        pipeline = IngestionPipeline(
            ckb=ckb,
            normalize_entities=True,
            max_relations_per_entity=3,
        )
        pipeline._prune_relations()
        # The high-confidence relation must survive
        assert high_conf_rel.id in ckb.relations

    def test_prune_empty_input(self):
        """No relations → no crash, no change."""
        ckb = CompanyKnowledgeBase()
        pipeline = IngestionPipeline(
            ckb=ckb,
            normalize_entities=True,
            max_relations_per_entity=7,
        )
        pipeline._prune_relations()  # should not raise
        assert len(ckb.relations) == 0
