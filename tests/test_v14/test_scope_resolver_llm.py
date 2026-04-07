"""Tests for LLM-enhanced ScopeResolver (A5 — Scope Resolver LLM-powered)."""

import pytest
from unittest.mock import MagicMock

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.ingestion.pipeline import (
    IngestionPipeline,
    SimpleEntityExtractor,
    SimpleRelationExtractor,
)
from vopa.v14.generation.scope_resolver import ScopeResolver
from vopa.v14.generation.output_profiles import get_profile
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


# Content with MANY entities so we can exceed budget easily
LARGE_CONTENT = """
# Sicurezza Alimentare

## Sistema HACCP
Sistema HACCP: metodologia per l'analisi dei pericoli e il controllo dei punti critici.

## Punto Critico
Punto Critico: fase del processo dove il controllo è essenziale per prevenire rischi.

## Piano Autocontrollo
Piano Autocontrollo: documento che descrive le procedure di sicurezza alimentare.

## Monitoraggio Igiene
Monitoraggio Igiene: attività sistematica di verifica delle condizioni igieniche.

## Registrazione Temperature
Registrazione Temperature: processo di documentazione delle temperature di conservazione.

## Formazione Personale
Formazione Personale: programma di addestramento del personale sulla sicurezza alimentare.

## Gestione Allergeni
Gestione Allergeni: procedure per identificare e comunicare la presenza di allergeni.

## Tracciabilita Prodotti
Tracciabilita Prodotti: sistema per seguire il percorso di un prodotto nella filiera.

## Sanificazione Ambienti
Sanificazione Ambienti: processo di pulizia e disinfezione degli ambienti di lavoro.

## Controllo Fornitori
Controllo Fornitori: valutazione e monitoraggio dei fornitori di materie prime.

## Analisi Microbiologica
Analisi Microbiologica: esame di laboratorio per verificare la presenza di microrganismi.

## Conservazione Alimenti
Conservazione Alimenti: tecniche per mantenere la qualita e sicurezza degli alimenti.

## Etichettatura Prodotti
Etichettatura Prodotti: informazioni obbligatorie sulle confezioni alimentari.

## Verifica Ispettiva
Verifica Ispettiva: controllo periodico da parte delle autorita competenti.

## Limite Critico
Limite Critico: valore massimo o minimo da rispettare per la sicurezza.

Il Sistema HACCP richiede conoscenza del Punto Critico.
Il Piano Autocontrollo si basa sul Sistema HACCP.
Il Monitoraggio Igiene è parte del Piano Autocontrollo.
La Registrazione Temperature è parte del Monitoraggio Igiene.
"""

SMALL_CONTENT = """
# Qualita Base

## Audit Interno
Audit Interno: processo sistematico per valutare la conformita.

## ISO 9001
ISO 9001: standard internazionale per la gestione della qualita.

L'Audit Interno richiede conoscenza dello standard ISO 9001.
"""


@pytest.fixture
def large_ckb():
    """CKB with many entities (>12) to trigger budget trimming."""
    ckb = CompanyKnowledgeBase()
    pipeline = IngestionPipeline(
        ckb=ckb,
        entity_extractor=SimpleEntityExtractor(),
        relation_extractor=SimpleRelationExtractor(),
    )
    doc = pipeline.ingest_text(LARGE_CONTENT, title="Sicurezza Alimentare")
    return ckb, doc


@pytest.fixture
def small_ckb():
    """CKB with few entities (under any reasonable budget)."""
    ckb = CompanyKnowledgeBase()
    pipeline = IngestionPipeline(
        ckb=ckb,
        entity_extractor=SimpleEntityExtractor(),
        relation_extractor=SimpleRelationExtractor(),
    )
    doc = pipeline.ingest_text(SMALL_CONTENT, title="Qualita Base")
    return ckb, doc


def _make_config(doc_id, max_modules=2):
    """Helper: create a CourseConfig with given doc and max_modules."""
    return CourseConfig(
        title="Corso Sicurezza Alimentare",
        language="it",
        audience=Audience(role="operatore alimentare", seniority=Seniority.ENTRY),
        scope=Scope(
            source_documents=[
                ScopeDocument(document_id=doc_id, priority=DocumentPriority.PRIMARY),
            ],
        ),
        structure=Structure(
            target_duration_minutes=30,
            max_modules=max_modules,
            difficulty=CourseDifficulty.BASE,
            module_format=ModuleFormat(
                include_hook=True,
                include_practice=True,
                include_recap=True,
                check_frequency=CheckFrequency.PER_MODULE,
            ),
        ),
        voice=VoiceConfig(
            tone=Tone.FRIENDLY,
            interaction_level=InteractionLevel.MEDIUM,
            flexibility=VoiceFlexibility.BALANCED,
        ),
        assessment=CourseAssessment(
            assessment_style=AssessmentStyle.QUIZ,
            passing_score=0.7,
        ),
    )


class MockScopeLLM:
    """Mock LLM that returns selected entity IDs."""

    def __init__(self, selected_ids=None):
        self._selected_ids = selected_ids

    def generate(self, system_prompt, user_prompt, max_tokens=4096, temperature=0.3):
        return "mock"

    def generate_json(self, system_prompt, user_prompt, max_tokens=4096, temperature=0.1):
        if self._selected_ids is not None:
            return {"selected_entity_ids": self._selected_ids}
        return {"selected_entity_ids": []}


# ============================================================
# Backward Compatibility Tests
# ============================================================


class TestBackwardCompat:
    def test_no_llm_same_as_original_under_budget(self, small_ckb):
        """Without LLM and under budget, behavior is identical to original."""
        ckb, doc = small_ckb
        config = _make_config(doc.id, max_modules=5)  # budget=30, way above entity count

        resolver = ScopeResolver(ckb)  # No LLM
        scope = resolver.resolve(config)

        assert len(scope.included_entity_ids) > 0

    def test_no_llm_deterministic_fallback_over_budget(self, large_ckb):
        """Without LLM and over budget, uses deterministic selection."""
        ckb, doc = large_ckb
        entity_count = len(ckb.entities)
        # Set budget below entity count
        config = _make_config(doc.id, max_modules=2)  # budget=12
        # Verify we actually have more entities than budget
        assert entity_count > 12, f"Need >12 entities for this test, got {entity_count}"

        resolver = ScopeResolver(ckb)  # No LLM
        scope = resolver.resolve(config)

        # Should have entities (trimmed but non-empty)
        assert len(scope.included_entity_ids) > 0

    def test_constructor_accepts_no_llm(self):
        """ScopeResolver(ckb) still works (backward compat)."""
        ckb = CompanyKnowledgeBase()
        resolver = ScopeResolver(ckb)
        assert resolver.llm is None

    def test_constructor_accepts_llm_kwarg(self):
        """ScopeResolver(ckb, llm=...) works."""
        ckb = CompanyKnowledgeBase()
        mock_llm = MagicMock()
        resolver = ScopeResolver(ckb, llm=mock_llm)
        assert resolver.llm is mock_llm


# ============================================================
# LLM Selection Tests
# ============================================================


class TestLLMSelection:
    def test_llm_called_when_over_budget(self, large_ckb):
        """LLM.generate_json is called when entities exceed budget."""
        ckb, doc = large_ckb
        config = _make_config(doc.id, max_modules=2)  # budget=12

        entity_ids = list(ckb.entities.keys())
        # Return a subset of valid IDs
        mock_llm = MockScopeLLM(selected_ids=entity_ids[:6])
        resolver = ScopeResolver(ckb, llm=mock_llm)

        # Spy on generate_json
        spy_llm = MagicMock(wraps=mock_llm)
        spy_llm.generate_json = MagicMock(
            return_value={"selected_entity_ids": entity_ids[:6]}
        )
        resolver.llm = spy_llm

        scope = resolver.resolve(config)

        # If there are more entities than budget, LLM should be called
        if len(ckb.entities) > 12:
            spy_llm.generate_json.assert_called_once()

    def test_llm_not_called_when_under_budget(self, small_ckb):
        """LLM is NOT called when entities are within budget."""
        ckb, doc = small_ckb
        config = _make_config(doc.id, max_modules=5)  # budget=30

        spy_llm = MagicMock()
        resolver = ScopeResolver(ckb, llm=spy_llm)
        scope = resolver.resolve(config)

        spy_llm.generate_json.assert_not_called()

    def test_llm_selection_respects_budget(self, large_ckb):
        """Even if LLM returns more IDs than budget, result is trimmed."""
        ckb, doc = large_ckb
        config = _make_config(doc.id, max_modules=2)  # budget=12
        entity_ids = list(ckb.entities.keys())

        # LLM returns more than budget
        mock_llm = MockScopeLLM(selected_ids=entity_ids[:20])
        resolver = ScopeResolver(ckb, llm=mock_llm)

        selected = resolver._llm_select_entities(entity_ids, 5, config)
        assert len(selected) <= 5

    def test_llm_filters_unknown_entity_ids(self, large_ckb):
        """Unknown IDs returned by LLM are filtered out."""
        ckb, doc = large_ckb
        config = _make_config(doc.id, max_modules=2)
        entity_ids = list(ckb.entities.keys())

        # Mix valid and invalid IDs
        mock_llm = MockScopeLLM(
            selected_ids=["fake-id-1", entity_ids[0], "fake-id-2", entity_ids[1]]
        )
        resolver = ScopeResolver(ckb, llm=mock_llm)

        selected = resolver._llm_select_entities(entity_ids, 10, config)
        assert "fake-id-1" not in selected
        assert "fake-id-2" not in selected
        assert entity_ids[0] in selected
        assert entity_ids[1] in selected

    def test_prerequisites_expanded_after_selection(self, large_ckb):
        """Prerequisites are expanded AFTER budget selection, not before."""
        ckb, doc = large_ckb
        config = _make_config(doc.id, max_modules=2)  # budget=12

        # Use LLM that returns a small subset
        entity_ids = list(ckb.entities.keys())
        mock_llm = MockScopeLLM(selected_ids=entity_ids[:3])
        resolver = ScopeResolver(ckb, llm=mock_llm)
        scope = resolver.resolve(config)

        # Scope may include more than 3 because prerequisites get expanded
        assert len(scope.included_entity_ids) >= 3

    def test_excludes_preserved_with_llm(self, large_ckb):
        """Excluded topics stay excluded even with LLM selection."""
        ckb, doc = large_ckb
        # Find an entity to exclude
        some_entity = list(ckb.entities.values())[0]
        config = _make_config(doc.id, max_modules=2)
        config.scope.exclude_topics = [some_entity.canonical_name]

        # LLM returns all IDs (including the one we want excluded)
        entity_ids = list(ckb.entities.keys())
        mock_llm = MockScopeLLM(selected_ids=entity_ids)
        resolver = ScopeResolver(ckb, llm=mock_llm)
        scope = resolver.resolve(config)

        assert some_entity.id not in scope.included_entity_ids
        assert some_entity.id in scope.excluded_entity_ids


# ============================================================
# Error Handling Tests
# ============================================================


class TestErrorHandling:
    def test_llm_error_falls_back_to_deterministic(self, large_ckb):
        """When LLM raises an exception, falls back to deterministic."""
        ckb, doc = large_ckb
        config = _make_config(doc.id, max_modules=2)

        failing_llm = MagicMock()
        failing_llm.generate_json.side_effect = Exception("API Error")

        resolver = ScopeResolver(ckb, llm=failing_llm)
        scope = resolver.resolve(config)

        # Should still work via deterministic fallback
        assert len(scope.included_entity_ids) > 0

    def test_invalid_json_falls_back(self, large_ckb):
        """When LLM returns invalid structure, falls back to deterministic."""
        ckb, doc = large_ckb
        config = _make_config(doc.id, max_modules=2)

        # LLM returns wrong key
        bad_llm = MagicMock()
        bad_llm.generate_json.return_value = {"wrong_key": []}

        resolver = ScopeResolver(ckb, llm=bad_llm)
        scope = resolver.resolve(config)

        # Empty selected_entity_ids triggers fallback
        assert len(scope.included_entity_ids) > 0

    def test_llm_returns_only_unknown_ids_falls_back(self, large_ckb):
        """When LLM returns only unknown IDs, falls back to deterministic."""
        ckb, doc = large_ckb
        config = _make_config(doc.id, max_modules=2)
        entity_ids = list(ckb.entities.keys())

        mock_llm = MockScopeLLM(selected_ids=["fake-1", "fake-2", "fake-3"])
        resolver = ScopeResolver(ckb, llm=mock_llm)

        selected = resolver._llm_select_entities(entity_ids, 10, config)
        # Should fallback to deterministic (all fakes filtered out)
        assert len(selected) > 0
        # All selected IDs should be valid
        for eid in selected:
            assert eid in ckb.entities


# ============================================================
# Budget Calculation Tests
# ============================================================


class TestBudgetCalculation:
    def test_budget_formula(self):
        """Budget = max_modules * entities_per_module from output profile."""
        ckb = CompanyKnowledgeBase()
        resolver = ScopeResolver(ckb)

        config = _make_config("dummy", max_modules=5)
        entities_per_module = get_profile(config.output_format)["entities_per_module"]
        assert resolver._calculate_budget(config) == 5 * entities_per_module

    def test_budget_min_modules(self):
        """min max_modules=2 → budget=2*6=12 for full_course."""
        ckb = CompanyKnowledgeBase()
        resolver = ScopeResolver(ckb)

        config = _make_config("dummy", max_modules=2)
        assert resolver._calculate_budget(config) == 12

    def test_budget_max_modules(self):
        """max max_modules=10 → budget=10*6=60 for full_course."""
        ckb = CompanyKnowledgeBase()
        resolver = ScopeResolver(ckb)

        config = _make_config("dummy", max_modules=10)
        assert resolver._calculate_budget(config) == 60

    def test_budget_concept_map_no_limit(self):
        """concept_map output format → no budget limit."""
        ckb = CompanyKnowledgeBase()
        resolver = ScopeResolver(ckb)

        config = _make_config("dummy", max_modules=2)
        config.output_format = "concept_map"
        assert resolver._calculate_budget(config) == 999_999


# ============================================================
# Entity Context Building Tests
# ============================================================


class TestEntityContext:
    def test_build_entity_context(self, large_ckb):
        """Entity context string includes name, type, graph degree."""
        ckb, doc = large_ckb
        resolver = ScopeResolver(ckb)

        entity_ids = list(ckb.entities.keys())[:3]
        context = resolver._build_entity_context(entity_ids)

        assert "Nome:" in context
        assert "Tipo:" in context
        assert "Grado grafo:" in context
        for eid in entity_ids:
            assert eid in context

    def test_build_entity_context_skips_missing(self):
        """Missing entity IDs are skipped silently."""
        ckb = CompanyKnowledgeBase()
        resolver = ScopeResolver(ckb)

        context = resolver._build_entity_context(["nonexistent-id"])
        assert context == ""


# ============================================================
# Deterministic Selection Tests
# ============================================================


class TestDeterministicSelect:
    def test_deterministic_respects_budget(self, large_ckb):
        """Deterministic selection returns at most budget entities."""
        ckb, doc = large_ckb
        resolver = ScopeResolver(ckb)

        entity_ids = list(ckb.entities.keys())
        selected = resolver._deterministic_select(entity_ids, 3)
        assert len(selected) == 3

    def test_deterministic_prefers_higher_scores(self, large_ckb):
        """Entities with higher importance_score + degree rank higher."""
        ckb, doc = large_ckb

        # Boost one entity's importance score
        target_entity = list(ckb.entities.values())[0]
        target_entity.importance_score = 100.0

        resolver = ScopeResolver(ckb)
        entity_ids = list(ckb.entities.keys())
        selected = resolver._deterministic_select(entity_ids, 1)

        assert selected[0] == target_entity.id


# === V16.3 Fix B: Audience Detection Tests ===

class TestAudienceDetection:
    """Tests for audience detection from document text."""

    def test_scope_resolver_detects_textbook(self):
        """Text with school keywords → audience 'studente'."""
        text = (
            "Questo capitolo del manuale scolastico introduce la lezione "
            "sugli studenti del liceo. Gli esercizi sono alla fine."
        )
        role = ScopeResolver.detect_audience_from_text(text)
        assert role == "studente"

    def test_default_audience_is_generic(self):
        """Text without school keywords → audience 'learner'."""
        text = "Descrizione generica di un processo aziendale."
        role = ScopeResolver.detect_audience_from_text(text)
        assert role == "learner"

    def test_default_audience_role_is_learner(self):
        """CourseConfig default audience role is 'learner' not empty."""
        config = CourseConfig()
        assert config.audience.role == "learner"
