"""Tests for EntityTypeDiscoverer with mock Anthropic client."""

import json
from unittest.mock import MagicMock

import pytest

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.ingestion.entity_type_discoverer import (
    DEFAULT_ENTITY_TYPES,
    EntityTypeDiscoverer,
)
from vopa.v14.models.ckb import EntityTypeDefinition


class MockTextBlock:
    def __init__(self, text: str):
        self.text = text


class MockResponse:
    def __init__(self, text: str):
        self.content = [MockTextBlock(text)]


SAMPLE_LITERATURE_TYPES = json.dumps(
    [
        {
            "name": "movimento_letterario",
            "description": "Correnti, scuole, tradizioni letterarie",
            "examples": ["Stil novo", "letteratura cortese"],
            "bloom_default": "understand",
            "teachability": "alta",
        },
        {
            "name": "genere_letterario",
            "description": "Forme e generi di produzione letteraria",
            "examples": ["epica", "lirica", "romanzo cortese"],
            "bloom_default": "understand",
            "teachability": "alta",
        },
        {
            "name": "figura_storica",
            "description": "Autori, personaggi, figure chiave",
            "examples": ["Dante Alighieri", "Raimbaut de Vaqueiras"],
            "bloom_default": "remember",
            "teachability": "media",
        },
        {
            "name": "opera",
            "description": "Testi e opere specifiche",
            "examples": ["Beowulf", "Cantar de mio Cid"],
            "bloom_default": "remember",
            "teachability": "bassa",
        },
        {
            "name": "concetto_culturale",
            "description": "Idee, valori, sistemi culturali",
            "examples": ["cortesia", "assetto feudale"],
            "bloom_default": "understand",
            "teachability": "alta",
        },
        {
            "name": "termine_tecnico",
            "description": "Lessico specialistico del dominio",
            "examples": ["volgare", "lingua d'oïl"],
            "bloom_default": "remember",
            "teachability": "media",
        },
    ]
)

SAMPLE_SAFETY_TYPES = json.dumps(
    [
        {
            "name": "procedura",
            "description": "Processo operativo, workflow da seguire",
            "examples": ["audit interno", "procedura di evacuazione"],
            "bloom_default": "apply",
            "teachability": "alta",
        },
        {
            "name": "normativa",
            "description": "Legge, regolamento, standard applicabile",
            "examples": ["D.Lgs 81/08", "GDPR"],
            "bloom_default": "understand",
            "teachability": "media",
        },
        {
            "name": "ruolo",
            "description": "Ruolo organizzativo con responsabilità specifiche",
            "examples": ["RSPP", "preposto"],
            "bloom_default": "understand",
            "teachability": "media",
        },
        {
            "name": "dispositivo",
            "description": "Strumento, attrezzatura, DPI",
            "examples": ["estintore", "casco protettivo"],
            "bloom_default": "apply",
            "teachability": "media",
        },
    ]
)


@pytest.fixture
def mock_client():
    client = MagicMock()
    client.messages.create.return_value = MockResponse(SAMPLE_LITERATURE_TYPES)
    return client


@pytest.fixture
def discoverer(mock_client):
    return EntityTypeDiscoverer(client=mock_client)


class TestDiscover:
    def test_returns_definitions(self, discoverer):
        result = discoverer.discover(sample_text="Testo di letteratura medievale...")
        assert isinstance(result, list)
        assert all(isinstance(d, EntityTypeDefinition) for d in result)

    def test_discovers_correct_count(self, discoverer):
        result = discoverer.discover(sample_text="Testo...")
        assert len(result) == 6  # Literature example has 6 types

    def test_definition_fields(self, discoverer):
        result = discoverer.discover(sample_text="Testo...")
        first = result[0]
        assert first.name == "movimento_letterario"
        assert first.description == "Correnti, scuole, tradizioni letterarie"
        assert "Stil novo" in first.examples
        assert first.bloom_default == "understand"
        assert first.teachability == "alta"

    def test_names_are_snake_case(self, discoverer):
        result = discoverer.discover(sample_text="Testo...")
        for d in result:
            assert "_" in d.name or d.name.isalpha()
            assert " " not in d.name
            assert d.name == d.name.lower()

    def test_safety_domain(self, mock_client):
        mock_client.messages.create.return_value = MockResponse(SAMPLE_SAFETY_TYPES)
        discoverer = EntityTypeDiscoverer(client=mock_client)
        result = discoverer.discover(sample_text="Documento sicurezza...")
        assert len(result) == 4
        names = [d.name for d in result]
        assert "procedura" in names
        assert "normativa" in names

    def test_empty_text_returns_defaults(self, discoverer):
        result = discoverer.discover(sample_text="")
        assert len(result) == len(DEFAULT_ENTITY_TYPES)
        assert result[0].name == "concept"


class TestFallback:
    def test_api_error_returns_defaults(self, mock_client):
        mock_client.messages.create.side_effect = Exception("API error")
        discoverer = EntityTypeDiscoverer(client=mock_client)
        result = discoverer.discover(sample_text="Some text")
        assert len(result) == len(DEFAULT_ENTITY_TYPES)
        assert result[0].name == "concept"

    def test_invalid_json_returns_defaults(self, mock_client):
        mock_client.messages.create.return_value = MockResponse("not valid json")
        discoverer = EntityTypeDiscoverer(client=mock_client)
        result = discoverer.discover(sample_text="Some text")
        assert len(result) == len(DEFAULT_ENTITY_TYPES)

    def test_empty_array_returns_defaults(self, mock_client):
        mock_client.messages.create.return_value = MockResponse("[]")
        discoverer = EntityTypeDiscoverer(client=mock_client)
        result = discoverer.discover(sample_text="Some text")
        assert len(result) == len(DEFAULT_ENTITY_TYPES)

    def test_single_item_returns_defaults(self, mock_client):
        """Fewer than 2 types is treated as failure."""
        single = json.dumps([{"name": "only_one", "description": "Solo uno"}])
        mock_client.messages.create.return_value = MockResponse(single)
        discoverer = EntityTypeDiscoverer(client=mock_client)
        result = discoverer.discover(sample_text="Some text")
        assert len(result) == len(DEFAULT_ENTITY_TYPES)


class TestParseResponse:
    def test_handles_code_block(self, mock_client):
        code_block = f"```json\n{SAMPLE_LITERATURE_TYPES}\n```"
        mock_client.messages.create.return_value = MockResponse(code_block)
        discoverer = EntityTypeDiscoverer(client=mock_client)
        result = discoverer.discover(sample_text="Text")
        assert len(result) == 6

    def test_normalizes_name_spaces(self, mock_client):
        types_json = json.dumps(
            [
                {"name": "My Type Name", "description": "desc", "examples": []},
                {"name": "another one", "description": "desc", "examples": []},
                {"name": "UPPER_CASE", "description": "desc", "examples": []},
            ]
        )
        mock_client.messages.create.return_value = MockResponse(types_json)
        discoverer = EntityTypeDiscoverer(client=mock_client)
        result = discoverer.discover(sample_text="Text")
        assert result[0].name == "my_type_name"
        assert result[1].name == "another_one"
        assert result[2].name == "upper_case"

    def test_validates_bloom_level(self, mock_client):
        types_json = json.dumps(
            [
                {"name": "a", "description": "d", "bloom_default": "INVALID"},
                {"name": "b", "description": "d", "bloom_default": "apply"},
                {"name": "c", "description": "d"},  # Missing defaults to understand
            ]
        )
        mock_client.messages.create.return_value = MockResponse(types_json)
        discoverer = EntityTypeDiscoverer(client=mock_client)
        result = discoverer.discover(sample_text="Text")
        assert result[0].bloom_default == "understand"  # Invalid → default
        assert result[1].bloom_default == "apply"  # Valid kept
        assert result[2].bloom_default == "understand"  # Missing → default

    def test_validates_teachability(self, mock_client):
        types_json = json.dumps(
            [
                {"name": "a", "description": "d", "teachability": "INVALID"},
                {"name": "b", "description": "d", "teachability": "bassa"},
                {"name": "c", "description": "d"},
            ]
        )
        mock_client.messages.create.return_value = MockResponse(types_json)
        discoverer = EntityTypeDiscoverer(client=mock_client)
        result = discoverer.discover(sample_text="Text")
        assert result[0].teachability == "alta"  # Invalid → default
        assert result[1].teachability == "bassa"  # Valid kept
        assert result[2].teachability == "alta"  # Missing → default

    def test_caps_at_8_types(self, mock_client):
        many_types = json.dumps(
            [{"name": f"type_{i}", "description": f"desc {i}"} for i in range(12)]
        )
        mock_client.messages.create.return_value = MockResponse(many_types)
        discoverer = EntityTypeDiscoverer(client=mock_client)
        result = discoverer.discover(sample_text="Text")
        assert len(result) == 8

    def test_skips_items_without_name(self, mock_client):
        types_json = json.dumps(
            [
                {"description": "no name"},
                {"name": "valid", "description": "has name"},
                {"name": "also_valid", "description": "has name too"},
            ]
        )
        mock_client.messages.create.return_value = MockResponse(types_json)
        discoverer = EntityTypeDiscoverer(client=mock_client)
        result = discoverer.discover(sample_text="Text")
        assert len(result) == 2
        assert result[0].name == "valid"


class TestCallsApi:
    def test_passes_system_prompt(self, discoverer, mock_client):
        discoverer.discover(sample_text="Text")
        call = mock_client.messages.create.call_args
        assert "instructional designer" in call.kwargs["system"].lower()

    def test_passes_user_context(self, discoverer, mock_client):
        discoverer.discover(
            sample_text="Testo sulla sicurezza",
            course_objective="Formazione sicurezza",
            audience_role="operaio",
            audience_seniority="entry",
            focus_areas="normative, DPI",
            difficulty="base",
        )
        call = mock_client.messages.create.call_args
        user_msg = call.kwargs["messages"][0]["content"]
        assert "sicurezza" in user_msg.lower()
        assert "operaio" in user_msg
        assert "normative" in user_msg

    def test_truncates_long_sample(self, discoverer, mock_client):
        long_text = "x" * 20000
        discoverer.discover(sample_text=long_text)
        call = mock_client.messages.create.call_args
        user_msg = call.kwargs["messages"][0]["content"]
        # Sample should be truncated to ~6000 chars
        assert len(user_msg) < 8000

    def test_uses_specified_model(self, mock_client):
        discoverer = EntityTypeDiscoverer(client=mock_client, model="claude-haiku-3")
        discoverer.discover(sample_text="Text")
        call = mock_client.messages.create.call_args
        assert call.kwargs["model"] == "claude-haiku-3"


class TestCKBIntegration:
    def test_set_definitions_on_ckb(self, discoverer):
        ckb = CompanyKnowledgeBase()
        definitions = discoverer.discover(sample_text="Text")
        ckb.set_entity_type_definitions(definitions)
        assert len(ckb.entity_type_definitions) == 6

    def test_get_entity_type_names_dynamic(self, discoverer):
        ckb = CompanyKnowledgeBase()
        definitions = discoverer.discover(sample_text="Text")
        ckb.set_entity_type_definitions(definitions)
        names = ckb.get_entity_type_names()
        assert "movimento_letterario" in names
        assert len(names) == 6

    def test_get_entity_type_names_default(self):
        ckb = CompanyKnowledgeBase()
        names = ckb.get_entity_type_names()
        assert "concept" in names
        assert "procedure" in names
        assert len(names) == 8

    def test_stats_includes_definitions(self, discoverer):
        ckb = CompanyKnowledgeBase()
        definitions = discoverer.discover(sample_text="Text")
        ckb.set_entity_type_definitions(definitions)
        stats = ckb.stats()
        assert stats["entity_type_definitions"] == 6


class TestDefaultEntityTypes:
    def test_defaults_have_8_types(self):
        assert len(DEFAULT_ENTITY_TYPES) == 8

    def test_defaults_match_original_enum(self):
        names = {d.name for d in DEFAULT_ENTITY_TYPES}
        expected = {"concept", "procedure", "term", "role", "tool", "policy", "metric", "reference"}
        assert names == expected

    def test_defaults_have_valid_bloom(self):
        valid = {"remember", "understand", "apply", "analyze", "evaluate", "create"}
        for d in DEFAULT_ENTITY_TYPES:
            assert d.bloom_default in valid

    def test_defaults_have_valid_teachability(self):
        valid = {"alta", "media", "bassa"}
        for d in DEFAULT_ENTITY_TYPES:
            assert d.teachability in valid
