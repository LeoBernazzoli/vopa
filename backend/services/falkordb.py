"""FalkorDB CRUD helpers for knowledge graph operations.

Each document gets its own graph named ``kg_{document_id}``.
Functions are **synchronous** because the falkordb client is sync.
Call via ``asyncio.to_thread(fn, ...)`` from async code.
"""

import structlog
from falkordb import FalkorDB

from backend.config import get_settings

logger = structlog.get_logger(__name__)

_client: FalkorDB | None = None


def _get_client() -> FalkorDB:
    global _client
    if _client is None:
        settings = get_settings()
        _client = FalkorDB(host=settings.falkordb_host, port=settings.falkordb_port)
    return _client


def _graph_name(document_id: str) -> str:
    return f"kg_{document_id}"


# ---------------------------------------------------------------------------
# Graph lifecycle
# ---------------------------------------------------------------------------


def create_graph(document_id: str) -> str:
    """Create a new graph for a document and set up indexes. Returns graph name."""
    name = _graph_name(document_id)
    graph = _get_client().select_graph(name)
    graph.query("CREATE INDEX FOR (e:Entity) ON (e.name)")
    graph.query("CREATE INDEX FOR (e:Entity) ON (e.type)")
    graph.query("CREATE INDEX FOR (c:Chunk) ON (c.page)")
    graph.query("CREATE INDEX FOR (i:Image) ON (i.page)")
    graph.query("CREATE INDEX FOR (i:Image) ON (i.image_id)")
    logger.info("graph_created", graph=name)
    return name


def delete_graph(document_id: str) -> None:
    """Drop an entire document graph."""
    name = _graph_name(document_id)
    graph = _get_client().select_graph(name)
    graph.delete()
    logger.info("graph_deleted", graph=name)


# ---------------------------------------------------------------------------
# Node / edge creation
# ---------------------------------------------------------------------------


def add_entity(graph_name: str, entity: dict) -> None:
    """Add an Entity node to the graph."""
    graph = _get_client().select_graph(graph_name)
    graph.query(
        """CREATE (e:Entity {
            name: $name, type: $type, definition: $definition,
            aliases: $aliases, confidence: $confidence,
            importance_score: $importance_score, chunk_ids: $chunk_ids
        })""",
        params={
            "name": entity["name"],
            "type": entity["type"],
            "definition": entity.get("definition", ""),
            "aliases": entity.get("aliases", []),
            "confidence": entity.get("confidence", 1.0),
            "importance_score": entity.get("importance_score", 0.0),
            "chunk_ids": entity.get("chunk_ids", []),
        },
    )


def add_relation(graph_name: str, relation: dict) -> None:
    """Add a RELATES_TO edge between two Entity nodes.

    The semantic relation type (is_a, part_of, …) is stored as a property.
    """
    graph = _get_client().select_graph(graph_name)
    graph.query(
        """MATCH (a:Entity {name: $source}), (b:Entity {name: $target})
        CREATE (a)-[:RELATES_TO {
            type: $type, evidence_text: $evidence_text, confidence: $confidence
        }]->(b)""",
        params={
            "source": relation["source"],
            "target": relation["target"],
            "type": relation["type"],
            "evidence_text": relation.get("evidence_text", ""),
            "confidence": relation.get("confidence", 1.0),
        },
    )


def add_chunk(graph_name: str, chunk: dict) -> None:
    """Add a Chunk node to the graph."""
    graph = _get_client().select_graph(graph_name)
    graph.query(
        """CREATE (c:Chunk {
            chunk_id: $chunk_id, text: $text, page: $page,
            chapter_id: $chapter_id, section_id: $section_id
        })""",
        params={
            "chunk_id": chunk["chunk_id"],
            "text": chunk["text"],
            "page": chunk.get("page", 0),
            "chapter_id": chunk.get("chapter_id", ""),
            "section_id": chunk.get("section_id", ""),
        },
    )


def add_image(graph_name: str, image: dict) -> None:
    """Add an Image node to the graph."""
    graph = _get_client().select_graph(graph_name)
    graph.query(
        """MERGE (i:Image {image_id: $image_id})
        SET i.description = $description,
            i.page = $page,
            i.storage_path = $storage_path,
            i.ocr_text = $ocr_text,
            i.visual_type = $visual_type,
            i.confidence = $confidence,
            i.decorative_candidate = $decorative_candidate""",
        params={
            "image_id": image["image_id"],
            "description": image["description"],
            "page": image.get("page", 0),
            "storage_path": image["storage_path"],
            "ocr_text": image.get("ocr_text", ""),
            "visual_type": image.get("visual_type", "other"),
            "confidence": image.get("confidence", 0.0),
            "decorative_candidate": bool(image.get("decorative_candidate", False)),
        },
    )


def add_image_entity_link(
    graph_name: str,
    *,
    image_id: str,
    entity_name: str,
    relation_type: str = "ILLUSTRATES",
    confidence: float = 0.5,
) -> None:
    """Link an image node to an entity node."""
    graph = _get_client().select_graph(graph_name)
    graph.query(
        """MATCH (i:Image {image_id: $image_id}), (e:Entity {name: $entity_name})
        MERGE (i)-[r:IMAGE_RELATES]->(e)
        SET r.type = $relation_type, r.confidence = $confidence""",
        params={
            "image_id": image_id,
            "entity_name": entity_name,
            "relation_type": relation_type,
            "confidence": float(confidence),
        },
    )


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------


def get_entities(graph_names: list[str], filters: dict | None = None) -> list[dict]:
    """Query Entity nodes across one or more graphs."""
    client = _get_client()
    where_parts: list[str] = []
    params: dict = {}

    if filters:
        if "type" in filters:
            where_parts.append("e.type = $filter_type")
            params["filter_type"] = filters["type"]
        if "name_contains" in filters:
            where_parts.append("e.name CONTAINS $name_contains")
            params["name_contains"] = filters["name_contains"]
        if "min_confidence" in filters:
            where_parts.append("e.confidence >= $min_confidence")
            params["min_confidence"] = filters["min_confidence"]

    where = f" WHERE {' AND '.join(where_parts)}" if where_parts else ""
    cypher = f"MATCH (e:Entity){where} RETURN e"

    results: list[dict] = []
    for gname in graph_names:
        graph = client.select_graph(gname)
        for row in graph.query(cypher, params=params).result_set:
            node = row[0]
            results.append(
                {
                    "name": node.properties.get("name"),
                    "type": node.properties.get("type"),
                    "definition": node.properties.get("definition"),
                    "aliases": node.properties.get("aliases", []),
                    "confidence": node.properties.get("confidence"),
                    "importance_score": node.properties.get("importance_score", 0.0),
                    "chunk_ids": node.properties.get("chunk_ids", []),
                    "graph": gname,
                }
            )
    return results


def get_relations(graph_names: list[str], filters: dict | None = None) -> list[dict]:
    """Query RELATES_TO edges across one or more graphs."""
    client = _get_client()
    where_parts: list[str] = []
    params: dict = {}

    if filters:
        if "type" in filters:
            where_parts.append("r.type = $filter_type")
            params["filter_type"] = filters["type"]
        if "min_confidence" in filters:
            where_parts.append("r.confidence >= $min_confidence")
            params["min_confidence"] = filters["min_confidence"]

    where = f" WHERE {' AND '.join(where_parts)}" if where_parts else ""
    cypher = f"MATCH (a:Entity)-[r:RELATES_TO]->(b:Entity){where} RETURN a.name, r, b.name"

    results: list[dict] = []
    for gname in graph_names:
        graph = client.select_graph(gname)
        for row in graph.query(cypher, params=params).result_set:
            results.append(
                {
                    "source": row[0],
                    "type": row[1].properties.get("type"),
                    "evidence_text": row[1].properties.get("evidence_text"),
                    "confidence": row[1].properties.get("confidence"),
                    "target": row[2],
                    "graph": gname,
                }
            )
    return results


# ---------------------------------------------------------------------------
# Chunk retrieval
# ---------------------------------------------------------------------------


def get_chunks(graph_names: list[str]) -> list[dict]:
    """Retrieve all Chunk nodes across multiple graphs."""
    client = _get_client()
    results: list[dict] = []
    for gname in graph_names:
        graph = client.select_graph(gname)
        for row in graph.query("MATCH (c:Chunk) RETURN c").result_set:
            node = row[0]
            results.append(
                {
                    "chunk_id": node.properties.get("chunk_id"),
                    "text": node.properties.get("text", ""),
                    "page": node.properties.get("page"),
                    "chapter_id": node.properties.get("chapter_id", ""),
                    "section_id": node.properties.get("section_id", ""),
                    "graph": gname,
                }
            )
    return results


# ---------------------------------------------------------------------------
# Chunk retrieval (RAG context)
# ---------------------------------------------------------------------------


def get_chunks_by_ids(graph_names: list[str], chunk_ids: list[str]) -> list[dict]:
    """Retrieve Chunk nodes by their chunk_id across multiple graphs."""
    if not chunk_ids:
        return []
    client = _get_client()
    results: list[dict] = []
    for gname in graph_names:
        graph = client.select_graph(gname)
        for row in graph.query(
            "MATCH (c:Chunk) WHERE c.chunk_id IN $ids RETURN c",
            params={"ids": chunk_ids},
        ).result_set:
            node = row[0]
            results.append(
                {
                    "chunk_id": node.properties.get("chunk_id"),
                    "text": node.properties.get("text", ""),
                    "page": node.properties.get("page"),
                    "chapter_id": node.properties.get("chapter_id", ""),
                    "section_id": node.properties.get("section_id", ""),
                    "graph": gname,
                }
            )
    return results


def get_entity_evidence(graph_names: list[str], entity_names: list[str]) -> list[dict]:
    """Get evidence_text from relations involving specific entities."""
    if not entity_names:
        return []
    client = _get_client()
    results: list[dict] = []
    for gname in graph_names:
        graph = client.select_graph(gname)
        for row in graph.query(
            """MATCH (a:Entity)-[r:RELATES_TO]-(b:Entity)
            WHERE a.name IN $names
            RETURN a.name, r.type, r.evidence_text, b.name""",
            params={"names": entity_names},
        ).result_set:
            if row[2]:  # has evidence_text
                results.append(
                    {
                        "entity": row[0],
                        "relation_type": row[1],
                        "evidence_text": row[2],
                        "related_entity": row[3],
                        "graph": gname,
                    }
                )
    return results


def get_image_evidence(graph_names: list[str], entity_names: list[str]) -> list[dict]:
    """Get image-derived evidence connected to given entities."""
    if not entity_names:
        return []
    client = _get_client()
    results: list[dict] = []
    for gname in graph_names:
        graph = client.select_graph(gname)
        for row in graph.query(
            """MATCH (i:Image)-[r:IMAGE_RELATES]->(e:Entity)
            WHERE e.name IN $names
            RETURN e.name, i.description, i.ocr_text, i.page, i.visual_type, i.storage_path, r.type, r.confidence, i.decorative_candidate""",
            params={"names": entity_names},
        ).result_set:
            results.append(
                {
                    "entity": row[0],
                    "description": row[1] or "",
                    "ocr_text": row[2] or "",
                    "page": row[3] or 0,
                    "visual_type": row[4] or "other",
                    "storage_path": row[5] or "",
                    "relation_type": row[6] or "ILLUSTRATES",
                    "confidence": row[7] or 0.0,
                    "decorative_candidate": bool(row[8]) if row[8] is not None else False,
                    "graph": gname,
                }
            )
    return results


# ---------------------------------------------------------------------------
# Stats
# ---------------------------------------------------------------------------


def get_graph_stats(document_id: str) -> dict:
    """Return entity/relation/chunk/image counts for a document graph."""
    name = _graph_name(document_id)
    graph = _get_client().select_graph(name)

    def _count(cypher: str) -> int:
        rs = graph.query(cypher).result_set
        return rs[0][0] if rs else 0

    return {
        "entity_count": _count("MATCH (e:Entity) RETURN count(e)"),
        "relation_count": _count("MATCH ()-[r:RELATES_TO]->() RETURN count(r)"),
        "chunk_count": _count("MATCH (c:Chunk) RETURN count(c)"),
        "image_count": _count("MATCH (i:Image) RETURN count(i)"),
        "image_relation_count": _count(
            "MATCH (:Image)-[r:IMAGE_RELATES]->(:Entity) RETURN count(r)"
        ),
    }
