"""JSON recovery tests for model-agnostic LLM extractors."""

from __future__ import annotations

from types import SimpleNamespace

from vopa.v14.ingestion.llm_entity_extractor import LLMEntityExtractor
from vopa.v14.ingestion.llm_relation_extractor import LLMRelationExtractor


class MockLLM:
    def __init__(self, responses: list[str]) -> None:
        self._responses = responses
        self.calls = 0

    def generate(self, **_: object) -> str:
        idx = self.calls
        self.calls += 1
        if idx >= len(self._responses):
            return self._responses[-1]
        return self._responses[idx]


class _FallbackEntityExtractor:
    def extract_entities(
        self, text: str, section: str, document_id: str
    ) -> list[dict[str, object]]:
        return [
            {
                "canonical_name": "Fallback Concept",
                "entity_type": "concept",
                "definition": text[:80],
                "aliases": [],
                "confidence": 0.5,
            }
        ]


class _FallbackRelationExtractor:
    def extract_relations(self, entities, text: str, document_id: str) -> list[dict[str, object]]:
        source = entities[0].canonical_name
        target = entities[1].canonical_name if len(entities) > 1 else entities[0].canonical_name
        return [
            {
                "source_name": source,
                "target_name": target,
                "relation_type": "related_to",
                "confidence": 0.4,
                "evidence_text": text[:80],
                "prerequisite_strength": None,
            }
        ]


def test_llm_entity_parser_recovers_wrapped_json_object() -> None:
    raw = (
        "Output:\n"
        '{"entities":[{"canonical_name":"HACCP","entity_type":"concept","definition":"Sistema","aliases":[],"confidence":0.9}]}\n'
        "Fine."
    )
    entities = LLMEntityExtractor._parse_response(raw)
    assert len(entities) == 1
    assert entities[0]["canonical_name"] == "HACCP"


def test_llm_entity_parser_recovers_trailing_comma() -> None:
    raw = '[{"canonical_name":"Audit","entity_type":"procedure","definition":"Verifica","aliases":[],"confidence":0.8,},]'
    entities = LLMEntityExtractor._parse_response(raw)
    assert len(entities) == 1
    assert entities[0]["entity_type"] == "procedure"


def test_llm_entity_extractor_retries_once_on_parse_failure() -> None:
    llm = MockLLM(
        responses=[
            "Non-json output",
            '[{"canonical_name":"RSPP","entity_type":"role","definition":"Responsabile","aliases":[],"confidence":0.88}]',
        ]
    )
    extractor = LLMEntityExtractor(llm=llm)
    entities = extractor.extract_entities("testo", "sezione", "doc-1")
    assert len(entities) == 1
    assert llm.calls == 2


def test_llm_entity_extractor_falls_back_when_llm_returns_empty_array() -> None:
    llm = MockLLM(responses=["[]"])
    extractor = LLMEntityExtractor(llm=llm, fallback_extractor=_FallbackEntityExtractor())
    entities = extractor.extract_entities("Test fallback", "sezione", "doc-1")
    assert len(entities) == 1
    assert entities[0]["canonical_name"] == "Fallback Concept"
    assert llm.calls == 1


def test_llm_relation_parser_recovers_wrapped_json_object() -> None:
    raw = (
        "Relazioni trovate:\n"
        '{"relations":[{"source_name":"A","target_name":"B","relation_type":"related_to","confidence":0.75,"evidence_text":"A è collegato a B"}]}\n'
        "Grazie."
    )
    relations = LLMRelationExtractor._parse_response(raw, {"a", "b"})
    assert len(relations) == 1
    assert relations[0]["relation_type"] == "related_to"


def test_llm_relation_extractor_retries_once_on_parse_failure() -> None:
    entities = [
        SimpleNamespace(canonical_name="A", entity_type="concept", definition="x"),
        SimpleNamespace(canonical_name="B", entity_type="concept", definition="y"),
    ]
    llm = MockLLM(
        responses=[
            "Output non valido",
            '[{"source_name":"A","target_name":"B","relation_type":"prerequisite","confidence":0.9,"evidence_text":"A prima di B","prerequisite_strength":"hard"}]',
        ]
    )
    extractor = LLMRelationExtractor(llm=llm)
    relations = extractor.extract_relations(entities, "testo", "doc-1")
    assert len(relations) == 1
    assert relations[0]["relation_type"] == "prerequisite"
    assert llm.calls == 2


def test_llm_relation_extractor_falls_back_when_llm_returns_empty_array() -> None:
    entities = [
        SimpleNamespace(canonical_name="A", entity_type="concept", definition="x"),
        SimpleNamespace(canonical_name="B", entity_type="concept", definition="y"),
    ]
    llm = MockLLM(responses=["[]"])
    extractor = LLMRelationExtractor(llm=llm, fallback_extractor=_FallbackRelationExtractor())
    relations = extractor.extract_relations(entities, "testo", "doc-1")
    assert len(relations) == 1
    assert relations[0]["relation_type"] == "related_to"
    assert llm.calls == 1
