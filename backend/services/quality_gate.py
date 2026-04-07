"""KG Quality Gate — checks knowledge graph coverage before material generation.

Thresholds:
  >= 0.85  → green  (good to generate)
  0.60–0.84 → yellow (gaps; warn user, offer RAG fallback)
  < 0.60  → red    (block generation, suggest more docs)
"""

import asyncio
import json
import uuid

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import get_settings
from backend.models.document import Document
from backend.models.material import Material
from backend.models.project import ProjectDocument
from backend.services import falkordb as fdb
from backend.services.llm import call_llm

logger = structlog.get_logger(__name__)

GREEN_THRESHOLD = 0.85
YELLOW_THRESHOLD = 0.60


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


async def check_coverage(db: AsyncSession, material_id: uuid.UUID) -> dict:
    """Run KG Quality Gate on a material's source documents.

    Returns a dict matching the ``CoverageResult`` schema.
    Also persists ``coverage_score`` and ``coverage_report`` on the material row.
    """
    material = await db.get(Material, material_id)
    if material is None:
        raise ValueError(f"Material {material_id} not found")

    config = material.config or {}

    # --- Resolve document graph names ---
    graph_names = await _resolve_graph_names(db, material)

    if not graph_names:
        report = _empty_report("No processed documents with knowledge graphs found")
        await _persist_report(db, material, report)
        return report

    # --- Aggregate graph stats ---
    total_stats = await _aggregate_stats(graph_names)

    # --- Extract topics from config ---
    topics = _extract_topics(config)

    if not topics:
        score = _general_heuristic_score(total_stats)
        report = {
            "overall_score": score,
            "level": _score_to_level(score),
            "topics": [],
            "warnings": ["No specific topics in config — general coverage check applied"],
            "graph_stats": {
                "total_entities": total_stats["entity_count"],
                "total_relations": total_stats["relation_count"],
                "total_images": total_stats["image_count"],
                "total_image_relations": total_stats.get("image_relation_count", 0),
            },
        }
        await _persist_report(db, material, report)
        return report

    # --- Load all entities & relations once (cheaper than per-topic queries) ---
    all_entities = await asyncio.to_thread(fdb.get_entities, graph_names)
    all_relations = await asyncio.to_thread(fdb.get_relations, graph_names)

    # --- Evaluate each topic ---
    topic_results = []
    for topic in topics:
        result = await _evaluate_topic(topic, all_entities, all_relations)
        topic_results.append(result)

    overall_score = (
        sum(t["score"] for t in topic_results) / len(topic_results)
        if topic_results
        else 0.0
    )
    overall_score = round(overall_score, 3)
    level = _score_to_level(overall_score)

    warnings: list[str] = []
    if level == "yellow":
        warnings.append(
            "Some topics have limited coverage. You can proceed with RAG fallback "
            "for the gaps, or upload additional documents."
        )
    elif level == "red":
        warnings.append(
            "Insufficient knowledge graph coverage. Upload more documents "
            "covering the missing topics before generating."
        )

    report = {
        "overall_score": overall_score,
        "level": level,
        "topics": topic_results,
        "warnings": warnings,
        "graph_stats": {
            "total_entities": total_stats["entity_count"],
            "total_relations": total_stats["relation_count"],
            "total_images": total_stats["image_count"],
            "total_image_relations": total_stats.get("image_relation_count", 0),
        },
    }

    await _persist_report(db, material, report)
    return report


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _resolve_graph_names(
    db: AsyncSession, material: Material
) -> list[str]:
    """Get FalkorDB graph names for a material's documents."""
    doc_ids = material.source_document_ids
    if not doc_ids:
        stmt = select(ProjectDocument.document_id).where(
            ProjectDocument.project_id == material.project_id
        )
        result = await db.execute(stmt)
        doc_ids = [row[0] for row in result.all()]

    if not doc_ids:
        return []

    stmt = select(Document).where(Document.id.in_(doc_ids))
    result = await db.execute(stmt)
    docs = result.scalars().all()

    return [
        doc.falkordb_graph_id
        for doc in docs
        if doc.falkordb_graph_id and doc.status == "ready"
    ]


async def _aggregate_stats(graph_names: list[str]) -> dict:
    """Sum FalkorDB stats across multiple graphs."""
    totals = {
        "entity_count": 0,
        "relation_count": 0,
        "chunk_count": 0,
        "image_count": 0,
        "image_relation_count": 0,
    }
    for gn in graph_names:
        doc_id = gn.removeprefix("kg_")
        stats = await asyncio.to_thread(fdb.get_graph_stats, doc_id)
        for k in totals:
            totals[k] += stats.get(k, 0)
    return totals


async def _persist_report(
    db: AsyncSession, material: Material, report: dict
) -> None:
    """Store coverage results on the material row."""
    material.coverage_score = report["overall_score"]
    material.coverage_report = report
    await db.commit()


def _empty_report(warning: str) -> dict:
    return {
        "overall_score": 0.0,
        "level": "red",
        "topics": [],
        "warnings": [warning],
        "graph_stats": {
            "total_entities": 0,
            "total_relations": 0,
            "total_images": 0,
            "total_image_relations": 0,
        },
    }


def _extract_topics(config: dict) -> list[str]:
    """Pull topic list from the material config (multiple key conventions)."""
    for key in ("topic_focus", "root_topics", "topics"):
        value = config.get(key)
        if value:
            if isinstance(value, list):
                return [str(v) for v in value if v]
            if isinstance(value, str):
                return [t.strip() for t in value.split(",") if t.strip()]

    # Fallback: use objectives as topic proxies
    objectives = config.get("objectives")
    if objectives:
        if isinstance(objectives, list):
            return [str(o) for o in objectives if o]
        if isinstance(objectives, str):
            return [objectives]

    return []


def _score_to_level(score: float) -> str:
    if score >= GREEN_THRESHOLD:
        return "green"
    if score >= YELLOW_THRESHOLD:
        return "yellow"
    return "red"


def _general_heuristic_score(stats: dict) -> float:
    """Quick score when no explicit topics are available."""
    entities = stats.get("entity_count", 0)
    relations = stats.get("relation_count", 0)
    if entities == 0:
        return 0.0

    entity_part = min(entities / 30.0, 1.0)
    ratio = relations / entities
    relation_part = min(ratio / 2.0, 1.0)
    return round(0.6 * entity_part + 0.4 * relation_part, 3)


def _match_entities(topic: str, all_entities: list[dict]) -> list[dict]:
    """Find entities whose name, definition, or aliases overlap with *topic*."""
    topic_lower = topic.lower()
    topic_words = set(topic_lower.split())
    matched: list[dict] = []
    for ent in all_entities:
        name = (ent.get("name") or "").lower()
        definition = (ent.get("definition") or "").lower()
        aliases = [a.lower() for a in (ent.get("aliases") or [])]

        # Exact substring match
        if topic_lower in name or name in topic_lower or topic_lower in definition:
            matched.append(ent)
            continue
        # Alias match
        if any(topic_lower in a or a in topic_lower for a in aliases):
            matched.append(ent)
            continue
        # Token overlap: ≥50 % of topic words appear in name/definition
        text_words = set(name.split()) | set(definition.split())
        if topic_words and len(topic_words & text_words) / len(topic_words) >= 0.5:
            matched.append(ent)
    return matched


async def _evaluate_topic(
    topic: str,
    all_entities: list[dict],
    all_relations: list[dict],
) -> dict:
    """Evaluate KG coverage for a single topic (heuristic + LLM)."""
    matching_entities = _match_entities(topic, all_entities)
    matching_names = {e["name"] for e in matching_entities}
    matching_relations = [
        r
        for r in all_relations
        if r.get("source") in matching_names or r.get("target") in matching_names
    ]

    # Heuristic score
    entity_score = min(len(matching_entities) / 5.0, 1.0)
    relation_score = min(len(matching_relations) / 8.0, 1.0)
    heuristic = 0.5 * entity_score + 0.5 * relation_score

    # LLM analysis (Haiku 4.5 for cost efficiency)
    try:
        llm_result = await _llm_evaluate_topic(topic, matching_entities, matching_relations)
        llm_score = llm_result.get("score", heuristic)
        missing_concepts = llm_result.get("missing_concepts", [])
        suggestions = llm_result.get("suggestions", [])
        final_score = 0.4 * heuristic + 0.6 * llm_score
    except Exception as exc:
        logger.warning("llm_coverage_eval_failed", topic=topic, error=str(exc))
        final_score = heuristic
        missing_concepts = []
        suggestions = []

    return {
        "name": topic,
        "score": round(min(max(final_score, 0.0), 1.0), 3),
        "entity_count": len(matching_entities),
        "relation_count": len(matching_relations),
        "missing_concepts": missing_concepts,
        "suggestions": suggestions,
    }


async def _llm_evaluate_topic(
    topic: str,
    entities: list[dict],
    relations: list[dict],
) -> dict:
    """Ask Haiku 4.5 to assess coverage quality for one topic."""
    settings = get_settings()

    entity_summary = [
        {"name": e["name"], "type": e["type"], "definition": (e.get("definition") or "")[:120]}
        for e in entities[:30]
    ]
    relation_summary = [
        {"source": r["source"], "type": r["type"], "target": r["target"]}
        for r in relations[:30]
    ]

    messages = [
        {
            "role": "system",
            "content": (
                "You are a knowledge graph coverage analyzer for educational content. "
                "Given a topic and the entities/relations found in a knowledge graph, "
                "evaluate whether coverage is sufficient to generate quality learning material. "
                "Respond ONLY with a valid JSON object, no markdown or extra text."
            ),
        },
        {
            "role": "user",
            "content": json.dumps(
                {
                    "topic": topic,
                    "entities_found": entity_summary,
                    "relations_found": relation_summary,
                    "respond_with": {
                        "score": "float 0-1 (coverage adequacy)",
                        "missing_concepts": "list[str] — key concepts absent from the KG",
                        "suggestions": "list[str] — actionable improvements",
                    },
                },
                ensure_ascii=False,
            ),
        },
    ]

    raw = await call_llm(
        messages, model=settings.analysis_model, temperature=0.1, max_tokens=1024
    )

    # Strip potential markdown fences
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        lines = cleaned.split("\n")
        cleaned = "\n".join(lines[1:-1] if lines[-1].startswith("```") else lines[1:])

    return json.loads(cleaned)
