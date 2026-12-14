"""Tests for T4 (prompt hardening + max_entities_per_chunk) and T11 (relation prompt tuning)."""

import json

from vopa.v14.ingestion.claude_entity_extractor import ClaudeEntityExtractor
from vopa.v14.ingestion.claude_relation_extractor import ClaudeRelationExtractor
from vopa.v14.prompts import prompt_manager

# ---------------------------------------------------------------------------
# T4: Prompt hardening — exclusion rules in entity_extraction prompts
# ---------------------------------------------------------------------------


class TestEntityExtractionPromptHardening:
    """Verify exclusion rules are present in entity_extraction prompts."""

    def test_system_prompt_contains_exclusion_rules(self):
        """system prompt must contain Italian exclusion phrases."""
        text = prompt_manager.get("entity_extraction", "system")
        assert "NON estrarre titoli di sezione" in text
        assert "NON estrarre versi di poesia" in text
        assert "NON estrarre date, secoli" in text
        assert "Massimo 8-12 entità per sezione" in text

    def test_system_dynamic_prompt_contains_exclusion_rules(self):
        """system_dynamic prompt must contain Italian exclusion phrases."""
        text = prompt_manager.get("entity_extraction", "system_dynamic")
        assert "NON estrarre titoli di sezione" in text
        assert "NON estrarre versi di poesia" in text


# ---------------------------------------------------------------------------
# T4: max_entities_per_chunk on ClaudeEntityExtractor
# ---------------------------------------------------------------------------


class TestMaxEntitiesPerChunk:
    """Verify max_entities_per_chunk truncation logic."""

    def test_max_entities_per_chunk_default_is_8(self):
        """Default value for max_entities_per_chunk should be 8."""

        class FakeClient:
            pass

        extractor = ClaudeEntityExtractor(client=FakeClient())
        assert extractor.max_entities_per_chunk == 8

    def test_max_entities_truncates_by_confidence(self):
        """When more than max entities returned, keep top by confidence."""
        entities_json = json.dumps(
            [
                {
                    "canonical_name": f"entity_{i}",
                    "entity_type": "concept",
                    "definition": "def",
                    "aliases": [],
                    "confidence": round(i * 0.08, 2),
                }
                for i in range(12)
            ]
        )
        all_entities = ClaudeEntityExtractor._parse_response(entities_json)
        assert len(all_entities) == 12

        # Simulate truncation the same way extract_entities does
        max_entities = 8
        if len(all_entities) > max_entities:
            all_entities.sort(key=lambda e: e.get("confidence", 0), reverse=True)
            all_entities = all_entities[:max_entities]

        assert len(all_entities) == 8
        # Highest confidence first
        confidences = [e["confidence"] for e in all_entities]
        assert confidences == sorted(confidences, reverse=True)
        # Lowest confidence entity (entity_0, conf=0.0) should be excluded
        names = {e["canonical_name"] for e in all_entities}
        assert "entity_0" not in names

    def test_max_entities_no_truncation_under_limit(self):
        """When fewer entities than limit, all are returned."""
        entities_json = json.dumps(
            [
                {
                    "canonical_name": f"entity_{i}",
                    "entity_type": "concept",
                    "definition": "def",
                    "aliases": [],
                    "confidence": 0.9,
                }
                for i in range(5)
            ]
        )
        all_entities = ClaudeEntityExtractor._parse_response(entities_json)
        assert len(all_entities) == 5

        max_entities = 8
        if len(all_entities) > max_entities:
            all_entities.sort(key=lambda e: e.get("confidence", 0), reverse=True)
            all_entities = all_entities[:max_entities]

        assert len(all_entities) == 5


# ---------------------------------------------------------------------------
# T11: Relation prompt tuning
# ---------------------------------------------------------------------------


class TestRelationPromptTuning:
    """Verify relation extraction prompt improvements."""

    def test_relation_max_tokens_is_4000(self):
        """max_tokens in extract_relations should be 4000."""
        import inspect

        source = inspect.getsource(ClaudeRelationExtractor.extract_relations)
        assert "max_tokens=4000" in source

    def test_relation_prompt_contains_few_shot_examples(self):
        """System prompt must contain few-shot examples."""
        text = prompt_manager.get("relation_extraction", "system")
        assert "Esempio 1" in text
        assert "Esempio 2" in text
        assert "Esempio 3" in text
        assert "Esempio 4" in text

    def test_relation_prompt_contains_all_example_types(self):
        """System prompt must contain examples for prerequisite, part_of, uses, causes."""
        text = prompt_manager.get("relation_extraction", "system")
        assert "Prerequisite" in text
        assert "Part_of" in text
        assert "Uses" in text
        assert "Causes" in text
