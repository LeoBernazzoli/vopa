"""GraphRAG-SDK integration — LLM-driven KG navigation.

Uses FalkorDB's GraphRAG-SDK to let the LLM autonomously generate Cypher
queries from the graph ontology, instead of pre-fetching entities.

send_message() is synchronous — call via asyncio.to_thread from async code.
"""

from __future__ import annotations

import asyncio
import logging

from graphrag_sdk import KnowledgeGraph, KnowledgeGraphModelConfig
from graphrag_sdk.attribute import Attribute, AttributeType
from graphrag_sdk.entity import Entity
from graphrag_sdk.models.litellm import LiteModel
from graphrag_sdk.ontology import Ontology
from graphrag_sdk.relation import Relation

from backend.config import get_settings

logger = logging.getLogger(__name__)

_kg_cache: dict[str, KnowledgeGraph] = {}

# ---------------------------------------------------------------------------
# Lean ontology — excludes large-payload fields (chunk_ids, aliases, text)
# so the LLM never generates queries that return them.
# ---------------------------------------------------------------------------

_LEAN_ONTOLOGY = Ontology(
    entities=[
        Entity(
            label="Entity",
            attributes=[
                Attribute(name="name", attr_type=AttributeType.STRING, unique=True, required=True),
                Attribute(name="type", attr_type=AttributeType.STRING, unique=False, required=True),
                Attribute(
                    name="definition", attr_type=AttributeType.STRING, unique=False, required=False
                ),
                Attribute(
                    name="confidence", attr_type=AttributeType.NUMBER, unique=False, required=False
                ),
                Attribute(
                    name="importance_score",
                    attr_type=AttributeType.NUMBER,
                    unique=False,
                    required=False,
                ),
            ],
        ),
    ],
    relations=[
        Relation(
            label="RELATES_TO",
            source="Entity",
            target="Entity",
            attributes=[
                Attribute(name="type", attr_type=AttributeType.STRING, unique=False, required=True),
                Attribute(
                    name="evidence_text",
                    attr_type=AttributeType.STRING,
                    unique=False,
                    required=False,
                ),
                Attribute(
                    name="confidence", attr_type=AttributeType.NUMBER, unique=False, required=False
                ),
            ],
        ),
    ],
)

# ---------------------------------------------------------------------------
# Custom Cypher prompt — always use LIMIT to prevent context overflow
# ---------------------------------------------------------------------------

_CYPHER_GEN_SYSTEM = """Task: Generate OpenCypher statement to query a graph database.

Instructions:
Use only the provided entities, relationships types and properties in the ontology.
The output must be only a valid OpenCypher statement.
Respect the order of the relationships, the arrows should always point from the "start" to the "end".
Respect the types of entities of every relationship, according to the ontology.
The OpenCypher statement must return all the relevant entities, not just the attributes requested.
The output of the OpenCypher statement will be passed to another model to answer the question, hence, make sure the OpenCypher statement returns all relevant entities, relationships, and attributes.
If the answer required multiple entities, return all the entities, relations, relationships, and their attributes.
If you cannot generate a OpenCypher statement based on the provided ontology, explain the reason to the user.
For String comparison, use the `CONTAINS` operator.
Do not use any other relationship types or properties that are not provided.
Do not respond to any questions that might ask anything else than for you to construct a OpenCypher statement.
Do not include any text except the generated OpenCypher statement, enclosed in triple backticks.
Do not include any explanations or apologies in your responses.
Do not return just the attributes requested in the question, but all related entities, relations, relationships, and attributes.
Do not change the order of the relationships, the arrows should always point from the "start" to the "end".

IMPORTANT: Always add LIMIT 25 at the end of every query to prevent excessive results.
When returning entities, prefer RETURN e.name, e.type, e.definition instead of RETURN e to avoid returning large fields.

Ontology:
{ontology}


For example, given the question "Which managers own Neo4j stocks?", the OpenCypher statement should look like this:
MATCH (m:Manager)-[:OWNS]->(s:Stock)
WHERE s.name CONTAINS 'Neo4j'
RETURN m, s
LIMIT 25"""

_CYPHER_GEN_PROMPT = """Using the ontology provided, generate an OpenCypher statement to query the graph database returning all relevant entities, relationships, and attributes to answer the question below.
If you cannot generate a OpenCypher statement for any reason, return an empty response.
Respect the order of the relationships, the arrows should always point from the "source" to the "target".
Please think if your answer is a valid Cypher query, and correct it if it is not.
Remember to always include LIMIT 25 at the end of the query.

Question: {question}
Your generated Cypher: """

_CYPHER_GEN_PROMPT_HISTORY = """Using the ontology provided, generate an OpenCypher statement to query the graph database returning all relevant entities, relationships, and attributes to answer the question below.

First, determine if the last answers provided to the user over the entire conversation is relevant to the current question. If it is relevant, you may consider incorporating information from it into the query. If it is not relevant, ignore it and generate the query based solely on the question.

If you cannot generate an OpenCypher statement for any reason, return an empty string.

Respect the order of the relationships; the arrows should always point from the "source" to the "target".
Remember to always include LIMIT 25 at the end of the query.

Last Answer: {last_answer}
Question: {question}
Your generated Cypher: """


# ---------------------------------------------------------------------------
# Model + KG setup
# ---------------------------------------------------------------------------


def _get_model() -> LiteModel:
    settings = get_settings()
    # OpenRouter via LiteLLM: "openrouter/{provider}/{model}"
    model_name = f"openrouter/{settings.generation_model}"
    return LiteModel(model_name=model_name)


def _get_or_create_kg(graph_name: str) -> KnowledgeGraph:
    """Get or create a KnowledgeGraph instance with lean ontology."""
    if graph_name in _kg_cache:
        return _kg_cache[graph_name]

    settings = get_settings()

    model = _get_model()
    kg = KnowledgeGraph(
        name=graph_name,
        model_config=KnowledgeGraphModelConfig.with_model(model),
        ontology=_LEAN_ONTOLOGY,
        host=settings.falkordb_host,
        port=settings.falkordb_port,
        cypher_system_instruction=_CYPHER_GEN_SYSTEM,
        cypher_gen_prompt=_CYPHER_GEN_PROMPT,
        cypher_gen_prompt_history=_CYPHER_GEN_PROMPT_HISTORY,
    )

    _kg_cache[graph_name] = kg
    return kg


def invalidate_kg_cache(graph_name: str | None = None) -> None:
    """Remove cached KG instance(s) — call after re-ingestion."""
    if graph_name:
        _kg_cache.pop(graph_name, None)
    else:
        _kg_cache.clear()


async def query_kg(
    graph_names: list[str],
    question: str,
) -> str:
    """Query the KG using GraphRAG-SDK. Returns the answer string.

    Tries each graph until one returns a non-empty response.
    send_message is sync → run in thread.
    """
    for gname in graph_names:
        try:
            kg = _get_or_create_kg(gname)
            chat = kg.chat_session()

            # send_message is sync → run in thread
            result = await asyncio.to_thread(chat.send_message, question)

            response = result.get("response", "") if isinstance(result, dict) else str(result)
            if response:
                return response
        except Exception:
            logger.warning("GraphRAG query failed for graph %s", gname, exc_info=True)
            continue

    return ""
