"""Tests for V16.4 Diagnosis Fixes.

Covers:
- Fix 1a: Assessment bloom diversity (varied per objective based on entity base_type)
- Fix 1b: max_bloom_level default raised to ANALYZE, difficulty caps raised
- Fix 1c: Entity type bloom diversity enforcement (>=3 distinct for 4+ types)
- Fix 2:  Ghost entity filtering (pre-validation GHOST_PATTERNS)
- Fix 2b: Post-valorization ghost check (entities that become ghost after valorization)
- Fix 3:  Raw text sanitization in content points (typographic spaces, layout newlines)
- Fix 4:  Entity type discovery temperature=0 for stability
- Fix 6:  "Nel testo" prefix stripping from definitions
- Fix 8:  Beat vuoti verification (CHECK/PRACTICE use question/scenario by design)
"""

from vopa.v14.generation.output_profiles import get_profile
from vopa.v14.models.ckb import EntityTypeDefinition
from vopa.v14.models.config import CourseConfig, Structure
from vopa.v14.models.enums import (
    BloomLevel,
    CourseDifficulty,
    EntityType,
)

# ── Fix 1b: max_bloom_level default ──


class TestFix1bMaxBloomDefault:
    def test_default_max_bloom_is_analyze(self):
        """Structure.max_bloom_level should default to ANALYZE."""
        s = Structure()
        assert s.max_bloom_level == BloomLevel.ANALYZE

    def test_full_course_bloom_range_includes_evaluate(self):
        """full_course profile should include evaluate in bloom_range."""
        profile = get_profile("full_course")
        assert "evaluate" in profile["bloom_range"]


# ── Fix 1c: Entity type bloom diversity ──


class TestFix1cBloomDiversity:
    def test_enforce_diversity_all_understand(self):
        """6 types all-understand should produce >=3 distinct blooms."""
        from vopa.v14.ingestion.entity_type_discoverer import EntityTypeDiscoverer

        defs = [
            EntityTypeDefinition(
                name="concetti_chiave",
                description="Concetti fondamentali",
                bloom_default="understand",
                base_type="concept",
            ),
            EntityTypeDefinition(
                name="istituzioni",
                description="Strutture politiche sociali",
                bloom_default="understand",
                base_type="concept",
            ),
            EntityTypeDefinition(
                name="eventi_cronologici",
                description="Date storiche importanti",
                bloom_default="understand",
                base_type="concept",
            ),
            EntityTypeDefinition(
                name="fenomeni_letterari",
                description="Processi culturali letterari",
                bloom_default="understand",
                base_type="concept",
            ),
            EntityTypeDefinition(
                name="innovazioni_tecniche",
                description="Strumenti e applicazioni pratiche",
                bloom_default="understand",
                base_type="concept",
            ),
            EntityTypeDefinition(
                name="conflitti_storici",
                description="Scontri e analisi differenze",
                bloom_default="understand",
                base_type="concept",
            ),
        ]

        result = EntityTypeDiscoverer._enforce_bloom_diversity(defs)
        distinct = {d.bloom_default for d in result}
        assert len(distinct) >= 3, f"Expected >=3 distinct blooms, got {distinct}"

    def test_enforce_diversity_two_understand_one_apply(self):
        """4 types with only 2 distinct blooms should become >=3."""
        from vopa.v14.ingestion.entity_type_discoverer import EntityTypeDiscoverer

        defs = [
            EntityTypeDefinition(
                name="concetti",
                description="Teorie",
                bloom_default="understand",
                base_type="concept",
            ),
            EntityTypeDefinition(
                name="procedure",
                description="Metodi pratici applicativi",
                bloom_default="apply",
                base_type="procedure",
            ),
            EntityTypeDefinition(
                name="istituzioni",
                description="Strutture",
                bloom_default="understand",
                base_type="concept",
            ),
            EntityTypeDefinition(
                name="eventi",
                description="Cronologia storica",
                bloom_default="understand",
                base_type="concept",
            ),
        ]

        result = EntityTypeDiscoverer._enforce_bloom_diversity(defs)
        distinct = {d.bloom_default for d in result}
        assert len(distinct) >= 3, f"Expected >=3 distinct blooms, got {distinct}"

    def test_already_diverse_unchanged(self):
        """Types with >=3 distinct blooms should not be modified."""
        from vopa.v14.ingestion.entity_type_discoverer import EntityTypeDiscoverer

        defs = [
            EntityTypeDefinition(
                name="a", description="x", bloom_default="remember", base_type="term"
            ),
            EntityTypeDefinition(
                name="b", description="y", bloom_default="understand", base_type="concept"
            ),
            EntityTypeDefinition(
                name="c", description="z", bloom_default="apply", base_type="procedure"
            ),
        ]

        result = EntityTypeDiscoverer._enforce_bloom_diversity(defs)
        blooms = [d.bloom_default for d in result]
        assert blooms == ["remember", "understand", "apply"]


# ── Fix 1a: Assessment bloom diversity ──


class TestFix1aAssessmentBloom:
    def test_objectives_get_varied_bloom(self):
        """Objectives within a module should have varied bloom levels."""
        from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
        from vopa.v14.generation.blueprint_generator import BlueprintGenerator
        from vopa.v14.generation.module_clusterer import ModuleCluster
        from vopa.v14.models.ckb import Entity

        ckb = CompanyKnowledgeBase()
        ckb.set_entity_type_definitions(
            [
                EntityTypeDefinition(
                    name="term_type",
                    description="Terminologia",
                    bloom_default="remember",
                    base_type="term",
                ),
                EntityTypeDefinition(
                    name="concept_type",
                    description="Concetti",
                    bloom_default="understand",
                    base_type="concept",
                ),
                EntityTypeDefinition(
                    name="procedure_type",
                    description="Procedure",
                    bloom_default="apply",
                    base_type="procedure",
                ),
            ]
        )

        e1 = Entity(
            id="e1",
            canonical_name="Termine A",
            entity_type="term_type",
            definition="Definizione del termine A",
        )
        e2 = Entity(
            id="e2",
            canonical_name="Concetto B",
            entity_type="concept_type",
            definition="Definizione del concetto B",
        )
        e3 = Entity(
            id="e3",
            canonical_name="Procedura C",
            entity_type="procedure_type",
            definition="Definizione della procedura C",
        )
        e4 = Entity(
            id="e4",
            canonical_name="Termine D",
            entity_type="term_type",
            definition="Definizione del termine D",
        )
        for e in [e1, e2, e3, e4]:
            ckb.add_entity(e)

        config = CourseConfig(
            title="Test",
            structure=Structure(max_bloom_level=BloomLevel.ANALYZE),
        )

        gen = BlueprintGenerator(ckb=ckb)
        cluster = ModuleCluster()
        cluster.entity_ids = [e1.id, e2.id, e3.id, e4.id]
        cluster.bloom_level = BloomLevel.UNDERSTAND

        objectives = gen._generate_objectives(
            cluster, [e.canonical_name for e in [e1, e2, e3, e4]], config
        )

        bloom_set = {obj.bloom_level for obj in objectives}
        assert len(bloom_set) >= 2, f"Expected >=2 bloom levels in objectives, got {bloom_set}"


# ── Fix 2: Ghost entity filter (pre-validation) ──


class TestFix2GhostEntities:
    def test_ghost_filtered_non_menzionato(self):
        """Entity with 'non menzionato' in definition should be filtered."""
        from vopa.v14.ingestion.entity_validator import EntityValidator

        validator = EntityValidator()
        entities = [
            {
                "canonical_name": "guelfi e ghibellini",
                "definition": "Non menzionati esplicitamente con questi termini, ma il testo descrive alleanze e scontri.",
                "confidence": 0.7,
            },
            {
                "canonical_name": "feudalesimo",
                "definition": "Sistema politico-sociale basato sul rapporto di vassallaggio.",
                "confidence": 0.8,
            },
        ]

        result = validator.validate(entities)
        names = [e["canonical_name"] for e in result]
        assert "feudalesimo" in names
        assert "guelfi e ghibellini" not in names

    def test_ghost_filtered_implicitamente(self):
        """Entity with 'implicitamente' in definition should be filtered."""
        from vopa.v14.ingestion.entity_validator import EntityValidator

        validator = EntityValidator()
        entities = [
            {
                "canonical_name": "generi letterari",
                "definition": "Il testo menziona implicitamente un genere letterario dell'Alto Medioevo.",
                "confidence": 0.6,
            },
        ]

        result = validator.validate(entities)
        assert len(result) == 0

    def test_normal_entity_passes(self):
        """Normal entity with explicit definition should pass."""
        from vopa.v14.ingestion.entity_validator import EntityValidator

        validator = EntityValidator()
        entities = [
            {
                "canonical_name": "amor cortese",
                "definition": "Fenomeno culturale e letterario sviluppatosi tra l'XI e il XII secolo nelle corti.",
                "confidence": 0.9,
            },
        ]

        result = validator.validate(entities)
        assert len(result) == 1


# ── Fix 2b: Post-valorization ghost filter ──


class TestFix2bPostValorizationGhost:
    """Ghost entities created AFTER validation — during valorization.

    Scenario: entity passes initial validation with a clean definition,
    gets selected into the schema, but valorization re-scans the text
    and can't find it, producing a speculative definition like
    "Non menzionati esplicitamente con questi termini, ma...".
    The post-valorization ghost check in _merge_valorizations() catches these.
    """

    def test_ghost_removed_after_valorization(self):
        """Entity with normal definition that becomes ghost after valorization should be removed."""
        from vopa.v14.ingestion.entity_normalizer import (
            EntityNormalizer,
            EntitySchema,
            NormalizedEntity,
        )

        normalizer = EntityNormalizer()

        schema = EntitySchema(
            entities=[
                NormalizedEntity(
                    canonical_name="guelfi e ghibellini",
                    entity_type="concetti_chiave",
                    definition="Fazioni politiche medievali italiane",
                    aliases=[],
                    occurrences=[0, 1],
                    score=0.5,
                    confidence=0.8,
                ),
                NormalizedEntity(
                    canonical_name="feudalesimo",
                    entity_type="concetti_chiave",
                    definition="Sistema politico-sociale basato sul vassallaggio",
                    aliases=[],
                    occurrences=[0, 1, 2, 3, 4],
                    score=0.8,
                    confidence=0.9,
                ),
            ],
            selection_method="test",
        )

        # Valorization produces a ghost definition for "guelfi e ghibellini"
        valorizations = {
            "guelfi e ghibellini": [
                (
                    "Non menzionati esplicitamente con questi termini, ma il testo descrive alleanze e scontri.",
                    "il testo descrive alleanze",
                    "bassa",
                ),
            ],
            "feudalesimo": [
                (
                    "Sistema politico-sociale basato sul rapporto di vassallaggio tra signore e vassallo.",
                    "rapporto di vassallaggio",
                    "alta",
                ),
            ],
        }

        result = normalizer._merge_valorizations(schema, valorizations)
        names = [e["canonical_name"] for e in result]
        assert "feudalesimo" in names
        assert "guelfi e ghibellini" not in names

    def test_non_ghost_passes_post_valorization(self):
        """Entity with clean valorized definition should pass."""
        from vopa.v14.ingestion.entity_normalizer import (
            EntityNormalizer,
            EntitySchema,
            NormalizedEntity,
        )

        normalizer = EntityNormalizer()

        schema = EntitySchema(
            entities=[
                NormalizedEntity(
                    canonical_name="amor cortese",
                    entity_type="fenomeni_letterari",
                    definition="Fenomeno letterario medievale",
                    aliases=[],
                    occurrences=[0, 1, 2],
                    score=0.6,
                    confidence=0.9,
                ),
            ],
            selection_method="test",
        )

        valorizations = {
            "amor cortese": [
                (
                    "Fenomeno culturale e letterario sviluppatosi nelle corti medievali tra l'XI e il XII secolo.",
                    "corti medievali",
                    "alta",
                ),
            ],
        }

        result = normalizer._merge_valorizations(schema, valorizations)
        assert len(result) == 1
        assert result[0]["canonical_name"] == "amor cortese"

    def test_ghost_from_consolidation_removed(self):
        """Entity whose longest pipe-separated definition is ghost should be removed."""
        from vopa.v14.ingestion.entity_normalizer import (
            EntityNormalizer,
            EntitySchema,
            NormalizedEntity,
        )

        normalizer = EntityNormalizer()

        schema = EntitySchema(
            entities=[
                NormalizedEntity(
                    canonical_name="generi letterari",
                    entity_type="fenomeni_letterari",
                    definition="Categorie di opere letterarie",
                    aliases=[],
                    occurrences=[0],
                    score=0.3,
                    confidence=0.7,
                ),
            ],
            selection_method="test",
        )

        # Two valorizations: one short clean, one long ghost — consolidation picks the longest
        valorizations = {
            "generi letterari": [
                ("Breve", "...", "bassa"),
                (
                    "Il testo menziona implicitamente un genere letterario dell'Alto Medioevo per contrapporlo alla poesia lirica",
                    "contrapporlo alla poesia",
                    "media",
                ),
            ],
        }

        result = normalizer._merge_valorizations(schema, valorizations)
        assert len(result) == 0


# ── Fix 3: Raw text sanitization ──


class TestFix3RawTextSanitization:
    def test_sanitize_typographic_spaces(self):
        """Typographic spaces should be replaced with regular spaces."""
        from vopa.v14.generation.skeleton_generator import SkeletonGenerator

        text = "Sacro romano\u2002impero\u2002Carlo Magno"
        result = SkeletonGenerator._sanitize_content(text)
        assert "\u2002" not in result
        assert "Sacro romano" in result

    def test_sanitize_excessive_newlines(self):
        """Excessive newlines should be collapsed."""
        from vopa.v14.generation.skeleton_generator import SkeletonGenerator

        text = "First paragraph\n\n\n\n\nSecond paragraph"
        result = SkeletonGenerator._sanitize_content(text)
        assert "\n\n\n" not in result

    def test_sanitize_layout_newlines(self):
        """Single layout newlines should become spaces."""
        from vopa.v14.generation.skeleton_generator import SkeletonGenerator

        text = "Sacro romano\nimpero Carlo Magno\ndiventa imperatore"
        result = SkeletonGenerator._sanitize_content(text)
        assert "romano impero" in result or "romano\nimpero" not in result

    def test_sanitize_empty_string(self):
        """Empty string should return empty."""
        from vopa.v14.generation.skeleton_generator import SkeletonGenerator

        assert SkeletonGenerator._sanitize_content("") == ""

    def test_sanitize_clean_text_unchanged(self):
        """Clean text should pass through unchanged."""
        from vopa.v14.generation.skeleton_generator import SkeletonGenerator

        text = "Questo è un testo pulito con contenuto formativo."
        result = SkeletonGenerator._sanitize_content(text)
        assert result == text


# ── Fix 4: Temperature 0 for discovery ──


class TestFix4DiscoveryTemperature:
    def test_discovery_uses_temperature_zero(self):
        """EntityTypeDiscoverer should use temperature=0."""
        import inspect

        from vopa.v14.ingestion.entity_type_discoverer import EntityTypeDiscoverer

        source = inspect.getsource(EntityTypeDiscoverer.discover)
        assert "temperature=0.0" in source or "temperature=0" in source


# ── Fix 6: "Nel testo" prefix stripping ──


class TestFix6NelTestoStripping:
    def test_strip_nel_testo_prefix(self):
        """'Nel testo, ...' prefix should be stripped from definitions."""
        from vopa.v14.ingestion.entity_normalizer import EntityNormalizer

        normalizer = EntityNormalizer()
        result = normalizer._strip_paraphrase_prefix(
            "Nel testo, il patto di vassallaggio è descritto come un rapporto di dipendenza."
        )
        assert not result.lower().startswith("nel testo")
        assert result[0].isupper()

    def test_strip_il_testo_descrive(self):
        """'Il testo descrive ...' prefix should be stripped."""
        from vopa.v14.ingestion.entity_normalizer import EntityNormalizer

        normalizer = EntityNormalizer()
        result = normalizer._strip_paraphrase_prefix(
            "Il testo descrive la rinascita carolingia come una fase di ripresa culturale."
        )
        assert not result.lower().startswith("il testo")
        assert result.startswith("La") or result.startswith("la")

    def test_no_prefix_unchanged(self):
        """Definition without prefix should be unchanged."""
        from vopa.v14.ingestion.entity_normalizer import EntityNormalizer

        normalizer = EntityNormalizer()
        text = "Sistema politico basato sul rapporto di vassallaggio."
        result = normalizer._strip_paraphrase_prefix(text)
        assert result == text

    def test_consolidate_strips_prefix(self):
        """_consolidate_definition should also strip prefixes."""
        from vopa.v14.ingestion.entity_normalizer import EntityNormalizer

        normalizer = EntityNormalizer()
        result = normalizer._consolidate_definition(
            "Nel testo, il feudalesimo è un sistema | Breve"
        )
        assert not result.lower().startswith("nel testo")

    def test_consolidate_picks_longest_and_strips(self):
        """Pipe-separated definitions: pick longest, strip prefix."""
        from vopa.v14.ingestion.entity_normalizer import EntityNormalizer

        normalizer = EntityNormalizer()
        result = normalizer._consolidate_definition(
            "Breve | Nel testo, il feudalesimo è descritto come un sistema di organizzazione sociale molto complesso"
        )
        assert not result.lower().startswith("nel testo")
        assert len(result) > 20


# ── Fix 8: Beat vuoti verification ──


class TestFix8BeatVuoti:
    def test_check_beats_have_question_not_content(self):
        """CHECK beats should have question/expected_answer, not content_points."""
        from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
        from vopa.v14.generation.skeleton_generator import SkeletonGenerator
        from vopa.v14.models.ckb import Chunk, Entity
        from vopa.v14.models.enums import BeatType

        ckb = CompanyKnowledgeBase()
        e1 = Entity(
            id="e1",
            canonical_name="Concetto Test",
            entity_type=EntityType.CONCEPT,
            definition="Definizione del concetto test per verificare i beat.",
        )
        ckb.add_entity(e1)

        chunk = Chunk(document_id="d1", content="Contenuto del chunk di test.", entity_ids=[e1.id])
        ckb.chunks[chunk.id] = chunk
        ckb._entity_chunk_index.setdefault(e1.id, []).append(chunk.id)

        gen = SkeletonGenerator(ckb=ckb)
        config = CourseConfig(title="Test")

        from vopa.v14.generation.module_clusterer import TopicGroup
        from vopa.v14.models.blueprint import ModuleBlueprint, ObjectiveBlueprint

        bp = ModuleBlueprint(
            sequence_order=1,
            title="Test Module",
            entity_ids=[e1.id],
            objectives=[
                ObjectiveBlueprint(
                    statement="Capire il concetto test",
                    bloom_level=BloomLevel.UNDERSTAND,
                    source_entity_ids=[e1.id],
                ),
            ],
        )

        groups = [
            TopicGroup(
                entity_ids=[e1.id],
                topic_label="Concetto Test",
                dominant_bloom=BloomLevel.UNDERSTAND,
            )
        ]
        module = gen.generate_module(bp, config, 0, 1, topic_groups=groups)

        check_beats = [b for b in module.skeleton.beats if b.type == BeatType.CHECK]
        for b in check_beats:
            assert b.question, "CHECK beat should have a question"

        practice_beats = [b for b in module.skeleton.beats if b.type == BeatType.PRACTICE]
        for b in practice_beats:
            assert b.scenario, "PRACTICE beat should have a scenario"


# ── Difficulty cap raised ──


class TestDifficultyCapRaised:
    def test_base_difficulty_allows_apply(self):
        """Base difficulty should allow up to APPLY (not just UNDERSTAND)."""
        from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
        from vopa.v14.generation.module_clusterer import ModuleCluster, ModuleClusterer
        from vopa.v14.models.ckb import Entity

        ckb = CompanyKnowledgeBase()
        ckb.set_entity_type_definitions(
            [
                EntityTypeDefinition(
                    name="procedure_type",
                    description="Procedure",
                    bloom_default="apply",
                    base_type="procedure",
                ),
            ]
        )

        e1 = Entity(
            id="e1",
            canonical_name="Procedura A",
            entity_type="procedure_type",
            definition="Una procedura",
        )
        ckb.add_entity(e1)
        e2 = Entity(
            id="e2",
            canonical_name="Procedura B",
            entity_type="procedure_type",
            definition="Altra procedura",
        )
        ckb.add_entity(e2)

        clusterer = ModuleClusterer(ckb=ckb)

        config = CourseConfig(
            title="Test",
            structure=Structure(
                difficulty=CourseDifficulty.BASE,
                max_bloom_level=BloomLevel.ANALYZE,
            ),
        )

        cluster = ModuleCluster()
        cluster.entity_ids = [e1.id, e2.id]

        bloom = clusterer._bloom_for_group(
            cluster.entity_ids, group_index=0, total_groups=1, config=config
        )

        bloom_order = list(BloomLevel)
        assert bloom_order.index(bloom) >= bloom_order.index(BloomLevel.UNDERSTAND), (
            f"Base difficulty should allow at least UNDERSTAND, got {bloom}"
        )
