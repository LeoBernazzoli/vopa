"""Tests for the knowledge-graph quality gate that runs before material generation."""

import json
from unittest.mock import AsyncMock

import pytest

from backend.config import get_settings
from backend.models.document import Document
from backend.models.project import ProjectDocument
from backend.services import quality_gate as qg

# ---------------------------------------------------------------------------
# Scoring helpers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("score", "level"),
    [
        (1.0, "green"),
        (0.85, "green"),
        (0.849, "yellow"),
        (0.60, "yellow"),
        (0.599, "red"),
        (0.0, "red"),
    ],
)
def test_score_to_level_thresholds(score, level):
    assert qg._score_to_level(score) == level


class TestGeneralHeuristicScore:
    def test_empty_graph_scores_zero(self):
        assert qg._general_heuristic_score({"entity_count": 0, "relation_count": 12}) == 0.0

    def test_dense_graph_scores_one(self):
        assert qg._general_heuristic_score({"entity_count": 30, "relation_count": 60}) == 1.0

    def test_blends_entity_volume_and_relation_density(self):
        # 15 of 30 entities -> 0.5; one relation per entity -> 0.5
        assert qg._general_heuristic_score({"entity_count": 15, "relation_count": 15}) == 0.5


class TestExtractTopics:
    def test_list_value_skips_empty_entries(self):
        config = {"topic_focus": ["HACCP", "", "Allergeni"]}
        assert qg._extract_topics(config) == ["HACCP", "Allergeni"]

    def test_comma_separated_string(self):
        config = {"root_topics": "HACCP, catena del freddo ,"}
        assert qg._extract_topics(config) == ["HACCP", "catena del freddo"]

    def test_first_non_empty_key_wins(self):
        config = {"topic_focus": [], "topics": ["Allergeni"]}
        assert qg._extract_topics(config) == ["Allergeni"]

    def test_falls_back_to_objectives(self):
        assert qg._extract_topics({"objectives": "Riconoscere i CCP"}) == ["Riconoscere i CCP"]

    def test_no_topics(self):
        assert qg._extract_topics({"audience": "addetti di cucina"}) == []


class TestMatchEntities:
    ENTITIES = [
        {
            "name": "Punto critico di controllo",
            "definition": "Fase in cui un controllo è essenziale",
            "aliases": ["CCP"],
        },
        {
            "name": "Limite critico",
            "definition": "Valore che separa accettabile da inaccettabile",
            "aliases": [],
        },
        {
            "name": "Sanificazione",
            "definition": "Pulizia e disinfezione delle superfici",
            "aliases": None,
        },
    ]

    def matched_names(self, topic):
        return [entity["name"] for entity in qg._match_entities(topic, self.ENTITIES)]

    def test_matches_entity_name(self):
        assert self.matched_names("sanificazione") == ["Sanificazione"]

    def test_matches_alias(self):
        assert self.matched_names("CCP") == ["Punto critico di controllo"]

    def test_matches_on_token_overlap(self):
        assert self.matched_names("disinfezione superfici") == ["Sanificazione"]

    def test_unrelated_topic_matches_nothing(self):
        assert self.matched_names("allergeni") == []


# ---------------------------------------------------------------------------
# Topic evaluation (heuristic + LLM)
# ---------------------------------------------------------------------------

ALLERGEN_ENTITIES = [
    {"name": f"Allergene {i}", "type": "concept", "definition": ""} for i in range(1, 6)
]
ALLERGEN_RELATIONS = [
    {"source": "Allergene 1", "target": "Allergene 2", "type": "related_to"}
] * 4 + [{"source": "Etichetta", "target": "Lotto", "type": "related_to"}]


async def test_evaluate_topic_blends_heuristic_and_llm_scores(monkeypatch):
    llm = AsyncMock(
        return_value={
            "score": 0.5,
            "missing_concepts": ["Contaminazione crociata"],
            "suggestions": ["Aggiungere la procedura per gli allergeni"],
        }
    )
    monkeypatch.setattr(qg, "_llm_evaluate_topic", llm)

    result = await qg._evaluate_topic("allergene", ALLERGEN_ENTITIES, ALLERGEN_RELATIONS)

    # 5 entities -> 1.0, 4 of 8 relations -> 0.5: heuristic 0.75; 0.4 * 0.75 + 0.6 * 0.5
    assert result == {
        "name": "allergene",
        "score": 0.6,
        "entity_count": 5,
        "relation_count": 4,
        "missing_concepts": ["Contaminazione crociata"],
        "suggestions": ["Aggiungere la procedura per gli allergeni"],
    }
    topic, entities, relations = llm.await_args.args
    assert topic == "allergene"
    assert len(entities) == 5
    assert len(relations) == 4


async def test_evaluate_topic_falls_back_to_heuristic_when_llm_fails(monkeypatch):
    monkeypatch.setattr(qg, "_llm_evaluate_topic", AsyncMock(side_effect=RuntimeError("timeout")))

    result = await qg._evaluate_topic("allergene", ALLERGEN_ENTITIES, ALLERGEN_RELATIONS)

    assert result["score"] == 0.75
    assert result["missing_concepts"] == []
    assert result["suggestions"] == []


async def test_llm_evaluation_parses_fenced_json(monkeypatch):
    reply = '```json\n{"score": 0.9, "missing_concepts": [], "suggestions": ["ok"]}\n```'
    call_llm = AsyncMock(return_value=reply)
    monkeypatch.setattr(qg, "call_llm", call_llm)

    result = await qg._llm_evaluate_topic(
        "HACCP",
        [{"name": "CCP", "type": "concept", "definition": "Punto critico di controllo"}],
        [{"source": "CCP", "type": "has", "target": "Limite critico"}],
    )

    assert result == {"score": 0.9, "missing_concepts": [], "suggestions": ["ok"]}
    assert call_llm.await_args.kwargs["model"] == get_settings().analysis_model
    user_message = json.loads(call_llm.await_args.args[0][1]["content"])
    assert user_message["topic"] == "HACCP"
    assert user_message["entities_found"][0]["name"] == "CCP"


# ---------------------------------------------------------------------------
# check_coverage: the gate as the material pipeline calls it
# ---------------------------------------------------------------------------


async def _link_document(db, user, project, *, graph_id, status="ready"):
    document = Document(
        user_id=user.id,
        org_id=user.zitadel_org_id,
        filename=f"{graph_id}.pdf",
        original_filename=f"{graph_id}.pdf",
        mime_type="application/pdf",
        size_bytes=1024,
        minio_path=f"{user.id}/documents/{graph_id}.pdf",
        status=status,
        falkordb_graph_id=graph_id,
    )
    db.add(document)
    await db.flush()
    db.add(ProjectDocument(project_id=project.id, document_id=document.id))
    await db.commit()
    return document


async def test_check_coverage_blocks_without_processed_documents(db, test_material):
    report = await qg.check_coverage(db, test_material.id)

    assert report["level"] == "red"
    assert report["overall_score"] == 0.0
    assert report["warnings"] == ["No processed documents with knowledge graphs found"]
    await db.refresh(test_material)
    assert test_material.coverage_score == 0.0
    assert test_material.coverage_report == report


async def test_check_coverage_without_topics_scores_the_whole_graph(
    db, test_user, test_project, test_material, monkeypatch
):
    await _link_document(db, test_user, test_project, graph_id="kg_a")
    await _link_document(db, test_user, test_project, graph_id="kg_b")
    # Documents still processing are not part of the gate.
    await _link_document(db, test_user, test_project, graph_id="kg_c", status="processing")
    test_material.config = {"audience": "addetti di cucina"}
    await db.commit()

    stats = {
        "a": {"entity_count": 10, "relation_count": 10, "chunk_count": 4, "image_count": 1},
        "b": {
            "entity_count": 5,
            "relation_count": 20,
            "chunk_count": 2,
            "image_count": 0,
            "image_relation_count": 3,
        },
    }
    monkeypatch.setattr(qg.fdb, "get_graph_stats", lambda document_id: stats[document_id])

    report = await qg.check_coverage(db, test_material.id)

    # 15 of 30 entities -> 0.5 * 0.6; 2 relations per entity -> 1.0 * 0.4
    assert report["overall_score"] == 0.7
    assert report["level"] == "yellow"
    assert report["graph_stats"] == {
        "total_entities": 15,
        "total_relations": 30,
        "total_images": 1,
        "total_image_relations": 3,
    }
    await db.refresh(test_material)
    assert test_material.coverage_score == 0.7


async def test_check_coverage_reports_each_configured_topic(
    db, test_user, test_project, test_material, monkeypatch
):
    await _link_document(db, test_user, test_project, graph_id="kg_haccp")
    test_material.config = {"topic_focus": ["sanificazione", "allergeni"]}
    await db.commit()

    entities = [
        {"name": f"Sanificazione {i}", "type": "procedure", "definition": ""} for i in range(1, 6)
    ]
    relations = [{"source": "Sanificazione 1", "target": "Sanificazione 2", "type": "precedes"}] * 8
    monkeypatch.setattr(
        qg.fdb,
        "get_graph_stats",
        lambda document_id: {"entity_count": 5, "relation_count": 8, "image_count": 0},
    )
    monkeypatch.setattr(qg.fdb, "get_entities", lambda graph_names: entities)
    monkeypatch.setattr(qg.fdb, "get_relations", lambda graph_names: relations)
    monkeypatch.setattr(qg, "_llm_evaluate_topic", AsyncMock(side_effect=RuntimeError("offline")))

    report = await qg.check_coverage(db, test_material.id)

    assert [(topic["name"], topic["score"]) for topic in report["topics"]] == [
        ("sanificazione", 1.0),
        ("allergeni", 0.0),
    ]
    assert report["overall_score"] == 0.5
    assert report["level"] == "red"
    assert report["warnings"] == [
        "Insufficient knowledge graph coverage. Upload more documents "
        "covering the missing topics before generating."
    ]
