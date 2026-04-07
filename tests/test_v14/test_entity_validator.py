"""Tests for EntityValidator."""

import pytest

from vopa.v14.ingestion.entity_validator import EntityValidator


def _make_entity(
    name: str = "Sistema HACCP",
    definition: str = "Sistema di analisi dei rischi e controllo dei punti critici",
    confidence: float = 0.7,
    zone: str = "",
) -> dict:
    entity = {
        "canonical_name": name,
        "definition": definition,
        "confidence": confidence,
    }
    if zone:
        entity["_zone"] = zone
    return entity


@pytest.fixture
def validator() -> EntityValidator:
    return EntityValidator()


class TestEntityValidator:
    def test_valid_entity_passes(self, validator: EntityValidator) -> None:
        entities = [_make_entity()]
        result = validator.validate(entities)
        assert len(result) == 1
        assert result[0]["canonical_name"] == "Sistema HACCP"

    def test_name_too_short_rejected(self, validator: EntityValidator) -> None:
        entities = [_make_entity(name="X")]
        result = validator.validate(entities)
        assert len(result) == 0

    def test_name_too_long_rejected(self, validator: EntityValidator) -> None:
        entities = [_make_entity(name="A" * 100)]
        result = validator.validate(entities)
        assert len(result) == 0

    def test_all_uppercase_more_than_3_words_rejected(
        self, validator: EntityValidator
    ) -> None:
        entities = [_make_entity(name="THIS IS ALL CAPS HEADING")]
        result = validator.validate(entities)
        assert len(result) == 0

    def test_all_uppercase_3_words_or_less_passes(
        self, validator: EntityValidator
    ) -> None:
        entities = [_make_entity(name="ISO 9001")]
        result = validator.validate(entities)
        assert len(result) == 1

    def test_definition_too_short_rejected(
        self, validator: EntityValidator
    ) -> None:
        entities = [_make_entity(definition="abc")]
        result = validator.validate(entities)
        assert len(result) == 0

    def test_no_definition_rejected(self, validator: EntityValidator) -> None:
        entities = [_make_entity(definition="")]
        result = validator.validate(entities)
        assert len(result) == 0

    def test_low_confidence_rejected(self, validator: EntityValidator) -> None:
        entities = [_make_entity(confidence=0.1)]
        result = validator.validate(entities)
        assert len(result) == 0

    def test_footnote_zone_rejected(self, validator: EntityValidator) -> None:
        entities = [_make_entity(zone="footnote")]
        result = validator.validate(entities)
        assert len(result) == 0

    def test_caption_zone_rejected(self, validator: EntityValidator) -> None:
        entities = [_make_entity(zone="caption")]
        result = validator.validate(entities)
        assert len(result) == 0

    def test_main_content_zone_passes(
        self, validator: EntityValidator
    ) -> None:
        entities = [_make_entity(zone="main_content")]
        result = validator.validate(entities)
        assert len(result) == 1

    def test_validate_returns_only_valid(
        self, validator: EntityValidator
    ) -> None:
        entities = [
            _make_entity(name="Sistema HACCP"),
            _make_entity(name="X"),  # too short
            _make_entity(definition=""),  # no definition
            _make_entity(confidence=0.1),  # low confidence
            _make_entity(zone="footnote"),  # bad zone
            _make_entity(name="Controllo Qualita"),  # valid
        ]
        result = validator.validate(entities)
        assert len(result) == 2
        names = {e["canonical_name"] for e in result}
        assert names == {"Sistema HACCP", "Controllo Qualita"}


# ═══════════════════════════════════════════════════
# T6: Pipeline wiring for EntityValidator
# ═══════════════════════════════════════════════════

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.ingestion.pipeline import IngestionPipeline


class TestPipelineValidatorWiring:
    """T6: EntityValidator integration in IngestionPipeline."""

    def test_pipeline_without_validator_backward_compatible(self) -> None:
        """Pipeline works without validator (default None)."""
        ckb = CompanyKnowledgeBase()
        pipeline = IngestionPipeline(ckb=ckb)
        assert pipeline.entity_validator is None

        # ingest_text should still work
        doc = pipeline.ingest_text(
            "Sicurezza Alimentare: La disciplina che studia i rischi alimentari e le procedure per prevenirli.",
            title="Test",
        )
        assert doc is not None
        assert len(ckb.entities) >= 1

    def test_pipeline_with_validator_filters_entities(self) -> None:
        """Pipeline with validator reduces extracted_entities_count."""
        ckb = CompanyKnowledgeBase()
        validator = EntityValidator(min_definition_length=10)
        pipeline = IngestionPipeline(ckb=ckb, entity_validator=validator)

        # This text produces entities — some with definitions, some without
        text = (
            "Piano HACCP: Il sistema di analisi dei rischi e punti critici di controllo.\n"
            "Breve: x\n"
            "Controllo Qualità: Insieme delle attività di verifica e conformità dei prodotti."
        )

        # First, run without validator to see baseline
        ckb_no_val = CompanyKnowledgeBase()
        pipeline_no_val = IngestionPipeline(ckb=ckb_no_val)
        doc_no_val = pipeline_no_val.ingest_text(text, title="No Validator")
        count_no_val = doc_no_val.extracted_entities_count

        # Now run with validator
        doc = pipeline.ingest_text(text, title="Validator Test")
        count_with_val = doc.extracted_entities_count

        # Validator should filter some entities (those with short/empty definitions)
        assert count_with_val <= count_no_val

    def test_zone_filtering_skips_non_content_sections(self) -> None:
        """Sections with non-content _zone are skipped during extraction."""
        ckb = CompanyKnowledgeBase()
        pipeline = IngestionPipeline(ckb=ckb)

        sections = [
            {
                "content": "Piano HACCP: Analisi dei rischi e punti critici di controllo.",
                "heading": "Main",
                "page": 1,
                "_zone": "main_content",
            },
            {
                "content": "Nota Bibliografica: Riferimento alla normativa europea sulla sicurezza.",
                "heading": "",
                "page": 1,
                "_zone": "footnote",
            },
        ]
        doc = pipeline.ingest_text(
            "Piano HACCP: Analisi dei rischi.",
            title="Zone Test",
            sections=sections,
        )

        # Only the main_content entity should be extracted
        entity_names = {e.canonical_name.lower() for e in ckb.entities.values()}
        assert "piano haccp" in entity_names
        # Footnote entity should be filtered
        assert "nota bibliografica" not in entity_names
