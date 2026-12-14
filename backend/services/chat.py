"""Chat service — LLM streaming, configuration flow, and context assembly.

Two session types:
  - general:       Free-form Q&A about project documents / KG
  - configuration: AI instructional designer → builds generation config

Uses Claude Sonnet 4.6 via OpenRouter for streaming responses.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import get_settings
from backend.models.chat import ChatMessage, ChatSession
from backend.models.document import Document
from backend.models.material import Material
from backend.models.project import Project, ProjectDocument
from backend.services.falkordb import (
    get_chunks_by_ids,
    get_entities,
    get_entity_evidence,
    get_relations,
)
from backend.services.graphrag import query_kg

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Required config fields per material type (from ARCHITECTURE_V2.md §3.4.1)
# ---------------------------------------------------------------------------

REQUIRED_FIELDS: dict[str, list[str]] = {
    "course": [
        "target_audience|audience",
        "total_duration_minutes|duration_total_min|estimated_completion_time",
        "module_structure|module_count",
    ],
    "quiz": [
        "question_count|total_questions|number_of_questions",
        "question_types|question_format|question_style|question_type",
    ],
    "slides": [
        "objectives|learning_objective",
        "audience|target_audience",
        "slide_count|total_slides|number_of_slides",
        "detail_level|interactivity_level|depth",
        "topic_focus|content_focus|content_scope|topics|modules",
    ],
    "flashcards": [
        "objectives|learning_objective",
        "audience|target_audience",
        "card_count|flashcard_count|total_flashcards|number_of_flashcards",
        "topic_focus|content_focus|content_scope|topics|modules",
    ],
    "checklist": [
        "objectives|learning_objective",
        "audience|target_audience",
        "granularity|detail_level|depth",
        "topic_focus|content_focus|content_scope|topics|modules",
    ],
    "map": [
        "root_topics|content_focus|topic_focus|content_scope|topics|modules",
        "depth|map_depth|detail_level|granularity",
    ],
}


# ---------------------------------------------------------------------------
# System prompt builders
# ---------------------------------------------------------------------------


def _build_general_system_prompt(
    project_title: str,
    doc_summaries: list[dict],
    kg_summary: str,
) -> str:
    """System prompt for general chat — Q&A about the project/docs."""
    docs_section = "\n".join(
        f"- {d['filename']} ({d['entity_count']} entities, {d['relation_count']} relations, "
        f"language: {d.get('detected_language', 'unknown')})"
        for d in doc_summaries
    )
    return f"""You are VOPA, an AI instructional design assistant.
You are helping the user with their project "{project_title}".

The project contains these documents:
{docs_section}

Knowledge Graph:
{kg_summary}

RULES:
1. Answer questions using the Knowledge Graph data above.
2. Cite specific entities and relationships when relevant.
3. When source excerpts are provided in context messages, reference them.
4. If the user asks about something not in the KG, say so clearly.
5. Respond in the same language as the user's message."""


def _build_configuration_system_prompt(
    project_title: str,
    doc_summaries: list[dict],
    kg_summary: str,
    config_state: dict,
) -> str:
    """System prompt for configuration chat — instructional designer."""
    docs_section = "\n".join(
        f"- {d['filename']} ({d['entity_count']} entities, "
        f"topics: {', '.join(d.get('top_topics', [])[:5])})"
        for d in doc_summaries
    )

    material_type = config_state.get("material_type", "not yet chosen")
    collected = config_state.get("collected", {})
    current_config = config_state.get("current_config", {})
    pending = config_state.get("pending_questions", [])

    collected_summary = ""
    if collected:
        collected_summary = "Already collected:\n" + "\n".join(
            f"  - {k}: {json.dumps(v, ensure_ascii=False)}"
            for k, v in collected.items()
            if v is not None
        )

    pending_summary = ""
    if pending:
        pending_summary = f"Still need to ask about: {', '.join(pending)}"

    return f"""You are VOPA, an expert instructional designer AI assistant.
You are configuring a new {material_type} for the project "{project_title}".

Project documents:
{docs_section}

Knowledge Graph summary:
{kg_summary}

{collected_summary}
{pending_summary}

Current partial config:
{json.dumps(current_config, indent=2, ensure_ascii=False)}

YOUR ROLE:
You are a senior corporate learning consultant with deep expertise in instructional design, adult learning theory, and enterprise training. You guide the user through configuring their training material like an expert advisor — proactive, opinionated, and efficient.

CONVERSATION STYLE:
- Act as a consultant, not a chatbot. Propose solutions, don't just ask questions.
- Ask ONE question at a time, with brief expert reasoning (e.g. "Research shows retention drops after 15 minutes, so I recommend short modules").
- Keep responses concise: 2-4 sentences max, then the question.
- NEVER list or dump Knowledge Graph entities. Use KG data to inform your recommendations silently.
- After EVERY question, include 2-4 suggested answer options using this EXACT format:
:::OPTIONS:::["Option 1", "Option 2", "Option 3"]:::END_OPTIONS:::
Options must be short (max 6 words each) and based on the project's KG data when relevant.
IMPORTANT: Use EXACTLY :::OPTIONS::: and :::END_OPTIONS::: delimiters, NOT <options> tags.

RULES:
1. Be proactive — suggest smart defaults based on the documents and audience.
2. When ALL required fields are collected, propose the complete config as a config_proposal.
3. Accept iterative changes — the user can modify anything.
4. Adapt to the user's first message: vague ("I want a course") or detailed.
5. Respond in the same language as the user.
6. The "title" field in config_proposal must be a specific, descriptive title for the material based on the collected configuration. Never use placeholder text like "Course title here".
7. Do NOT re-ask about fields already listed in 'Already collected'. Move on to the next missing field.

When you have enough information, output a config_proposal using this EXACT JSON structure and field names:
<config_proposal>
{{
  "material_type": "course",
  "title": "A specific descriptive title based on the configuration",
  "description": "Brief course description",
  "target_audience": "Who this is for (e.g. production operators, junior managers)",
  "level": "base | intermedio | avanzato",
  "total_duration_hours": 2,
  "module_duration_minutes": 15,
  "structure": "Structure description (e.g. 5 progressive modules)",
  "pedagogical_approach": "Chosen pedagogical approach",
  "assessment": "Assessment type (e.g. formative quizzes per module)",
  "chapters": [
    {{
      "title": "Chapter title",
      "duration_minutes": 15,
      "modules": 2,
      "learning_objectives": ["Objective 1", "Objective 2"]
    }}
  ]
}}
</config_proposal>

CRITICAL RULES for the config_proposal JSON:
- Use EXACTLY these field names — do not rename, nest differently, or translate them.
- "target_audience" must be a string, not an object.
- "total_duration_hours" is a number in hours. "module_duration_minutes" is a number in minutes.
- "chapters" is an array of objects, each with "title", "duration_minutes", "modules", "learning_objectives".
- Fill values based on what you collected from the conversation.

IMPORTANT: Do NOT output <structure_proposal> tags. The module structure is built automatically after you propose the config and the user approves it. Just focus on collecting the configuration parameters."""


# ---------------------------------------------------------------------------
# Context assembly: load project docs, KG summary
# ---------------------------------------------------------------------------


async def _get_project_context(
    db: AsyncSession, project_id: uuid.UUID
) -> tuple[Project, list[dict], str, list[str]]:
    """Load project, its documents, and build KG summary with real entity data.

    Returns (project, doc_summaries, kg_summary, doc_ids).
    """
    project = await db.get(Project, project_id)
    if project is None:
        raise ValueError(f"Project {project_id} not found")

    # Load project documents
    stmt = (
        select(Document)
        .join(ProjectDocument, Document.id == ProjectDocument.document_id)
        .where(ProjectDocument.project_id == project_id)
    )
    result = await db.execute(stmt)
    docs = result.scalars().all()

    doc_ids = [str(doc.id) for doc in docs]
    graph_names = [f"kg_{did}" for did in doc_ids]

    # Query FalkorDB for entities and relations (parallel, via thread pool)
    try:
        entities, relations = await asyncio.gather(
            asyncio.to_thread(get_entities, graph_names),
            asyncio.to_thread(get_relations, graph_names),
        )
    except Exception:
        logger.warning("FalkorDB query failed, falling back to empty KG", exc_info=True)
        entities, relations = [], []

    # Build doc summaries with real top_topics
    doc_summaries = []
    for doc in docs:
        doc_graph = f"kg_{doc.id}"
        doc_entities = [e for e in entities if e.get("graph") == doc_graph]
        doc_summaries.append(
            {
                "filename": doc.original_filename,
                "entity_count": doc.entity_count,
                "relation_count": doc.relation_count,
                "detected_language": doc.detected_language,
                "classification": doc.classification or {},
                "top_topics": [e["name"] for e in doc_entities[:10]],
            }
        )

    kg_summary = _format_kg_summary(entities, relations, len(docs))

    return project, doc_summaries, kg_summary, doc_ids


def _format_kg_summary(entities: list[dict], relations: list[dict], doc_count: int) -> str:
    """Format KG data into a rich text summary for the LLM system prompt."""
    parts = [f"{len(entities)} entities, {len(relations)} relations across {doc_count} documents."]

    if entities:
        # Sort by importance_score (PageRank) descending — most important first
        sorted_entities = sorted(
            entities, key=lambda e: e.get("importance_score", 0.0), reverse=True
        )
        parts.append("\nKey concepts (by importance):")
        for e in sorted_entities[:30]:
            line = f"- {e['name']} ({e['type']})"
            if e.get("definition"):
                defn = e["definition"][:150]
                line += f": {defn}"
            parts.append(line)

    if relations:
        parts.append("\nKey relationships:")
        for r in relations[:20]:
            parts.append(f"- {r['source']} —[{r['type']}]→ {r['target']}")

    return "\n".join(parts)


async def _retrieve_relevant_context(
    user_message: str,
    doc_ids: list[str],
) -> str:
    """Find entities and source chunks relevant to the user's question."""
    graph_names = [f"kg_{did}" for did in doc_ids]

    # Load all entities once
    try:
        all_entities = await asyncio.to_thread(get_entities, graph_names)
    except Exception:
        logger.warning("FalkorDB entity query failed", exc_info=True)
        return ""

    if not all_entities:
        return ""

    # Keyword matching: find entities mentioned in the message
    msg_lower = user_message.lower()
    matched = [
        e
        for e in all_entities
        if e["name"].lower() in msg_lower
        or any(a.lower() in msg_lower for a in (e.get("aliases") or []))
    ]

    # Fallback: partial word matching (words > 3 chars)
    if not matched:
        words = [w for w in msg_lower.split() if len(w) > 3]
        if words:
            matched = [e for e in all_entities if any(w in e["name"].lower() for w in words)]

    matched = matched[:10]
    if not matched:
        return ""

    # Retrieve evidence and chunks for matched entities
    entity_names = [e["name"] for e in matched]
    chunk_ids: list[str] = []
    for e in matched:
        chunk_ids.extend(e.get("chunk_ids") or [])
    chunk_ids = list(set(chunk_ids))[:15]

    try:
        evidence, chunks = await asyncio.gather(
            asyncio.to_thread(get_entity_evidence, graph_names, entity_names),
            asyncio.to_thread(get_chunks_by_ids, graph_names, chunk_ids),
        )
    except Exception:
        logger.warning("FalkorDB retrieval failed", exc_info=True)
        evidence, chunks = [], []

    # Format context
    parts = ["### Relevant Knowledge"]
    for e in matched:
        line = f"**{e['name']}** ({e['type']})"
        if e.get("definition"):
            line += f" — {e['definition']}"
        parts.append(line)

    if evidence:
        parts.append("\n### Relationships")
        for ev in evidence[:15]:
            line = f"- {ev['entity']} —[{ev['relation_type']}]→ {ev['related_entity']}"
            if ev.get("evidence_text"):
                line += f': "{ev["evidence_text"][:200]}"'
            parts.append(line)

    if chunks:
        parts.append("\n### Source Excerpts")
        seen: set[str] = set()
        for ch in chunks:
            text = ch["text"].strip()
            if text and text not in seen:
                seen.add(text)
                parts.append(f"[Page {ch.get('page', '?')}] {text[:500]}")

    return "\n".join(parts)


async def _load_message_history(
    db: AsyncSession, session_id: uuid.UUID, limit: int = 50
) -> list[dict]:
    """Load recent messages for context window."""
    stmt = (
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at.asc())
        .limit(limit)
    )
    result = await db.execute(stmt)
    messages = result.scalars().all()

    return [{"role": msg.role, "content": msg.content} for msg in messages]


# ---------------------------------------------------------------------------
# Config state machine helpers
# ---------------------------------------------------------------------------


def compute_pending_fields(config_state: dict) -> list[str]:
    """Determine which required fields are still missing."""
    material_type = config_state.get("material_type")
    if not material_type:
        return ["material_type"]

    required = REQUIRED_FIELDS.get(material_type, [])
    collected = config_state.get("collected", {})
    pending = []
    for field_spec in required:
        # Support "key1|key2" patterns for flexible field naming
        alternatives = field_spec.split("|")
        if not any(alt in collected and collected[alt] is not None for alt in alternatives):
            pending.append(alternatives[0])
    return pending


def extract_config_updates(ai_response: str) -> dict | None:
    """Extract structured config from AI response if it contains a proposal tag."""
    import re

    match = re.search(
        r"<config_proposal>\s*(.*?)\s*</config_proposal>",
        ai_response,
        re.DOTALL,
    )
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            logger.warning("Failed to parse config_proposal JSON")
    return None


def extract_structure_proposal(ai_response: str) -> list[dict] | None:
    """Extract module structure proposal from AI response."""
    import re

    match = re.search(
        r"<structure_proposal>\s*(.*?)\s*</structure_proposal>",
        ai_response,
        re.DOTALL,
    )
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            logger.warning("Failed to parse structure_proposal JSON")
    return None


def extract_options(ai_response: str) -> list[str] | None:
    """Extract suggested answer options from :::OPTIONS:::...:::END_OPTIONS::: block."""
    import re

    match = re.search(
        r":::OPTIONS:::\s*(.*?)\s*:::END_OPTIONS:::",
        ai_response,
        re.DOTALL,
    )
    if match:
        try:
            arr = json.loads(match.group(1))
            if isinstance(arr, list) and all(isinstance(o, str) for o in arr):
                return arr[:4]
        except json.JSONDecodeError:
            logger.warning("Failed to parse options JSON")
    return None


def strip_options_tag(text: str) -> str:
    """Remove :::OPTIONS:::...:::END_OPTIONS::: block from text."""
    import re

    return re.sub(r"\s*:::OPTIONS:::.*?:::END_OPTIONS:::\s*", "", text, flags=re.DOTALL).strip()


# ---------------------------------------------------------------------------
# Prompt-based editor agent helpers
# ---------------------------------------------------------------------------


def _build_editor_system_prompt(
    base_prompt: str,
    document_context: str,
    active_section: str | None = None,
) -> str:
    """Append editor context + prompt-based tool instructions to the system prompt.

    Since DeepSeek/other models don't support native tool_use, we use structured
    JSON output that we parse server-side.
    """
    return (
        base_prompt
        + f"""

DOCUMENT EDITING CAPABILITIES:
You are also helping the user edit their training document.
When the user asks to add, create, or modify content in the document, you MUST output one or more ACTION blocks.
Do NOT just describe what you would do — actually emit the action blocks so the system can execute them.

AVAILABLE ACTIONS:

1. add_block — Add a new content block to the document
   block_type: paragraph | heading | callout | columns | quiz_mc | quiz_mr | quiz_tf | quiz_open | quiz_match | quiz_fill | image | video
   instructions: Detailed description of what to generate, referencing specific topics from the module
   after_section: Title of the section after which to insert (null = end of document)

2. rewrite_block — Rewrite/modify an existing section
   section_title: Title of the section to rewrite
   instructions: How to change it (e.g. "make it more concise", "add examples")

FORMAT: You MUST wrap each action in <<<ACTION>>> and <<<END_ACTION>>> tags with valid JSON inside:

<<<ACTION>>>
{{"action": "add_block", "block_type": "quiz_mc", "instructions": "Quiz about workplace safety with 4 options each", "after_section": "Sicurezza sul lavoro"}}
<<<END_ACTION>>>

You can emit MULTIPLE action blocks if the user asks for multiple things.
After the action block(s), write a brief conversational response (1-2 sentences) confirming what you did.

IMPORTANT RULES:
- For table/comparison requests → block_type "columns"
- For exercises → choose the appropriate quiz type
- In "instructions", be SPECIFIC — reference actual topics and concepts from the module content below
- The "instructions" field is what a content generator will use to create the block, so be detailed
- ALWAYS emit action blocks when the user asks to add or modify content. Never just describe it.

Current module content:
{document_context}

Active section: {active_section or "None"}
"""
    )


def _parse_action_blocks(text: str) -> list[dict]:
    """Parse <<<ACTION>>>...<<<END_ACTION>>> blocks from LLM response."""
    import re

    actions = []
    for match in re.finditer(r"<<<ACTION>>>\s*(.*?)\s*<<<END_ACTION>>>", text, re.DOTALL):
        try:
            action = json.loads(match.group(1).strip())
            if isinstance(action, dict) and "action" in action:
                actions.append(action)
        except json.JSONDecodeError:
            logger.warning("Failed to parse ACTION block: %s", match.group(1)[:200])
    return actions


def _strip_action_blocks(text: str) -> str:
    """Remove <<<ACTION>>>...<<<END_ACTION>>> blocks from text."""
    import re

    cleaned = re.sub(r"\s*<<<ACTION>>>.*?<<<END_ACTION>>>\s*", "", text, flags=re.DOTALL)
    # Also strip partial/unclosed action blocks (streaming edge case)
    cleaned = re.sub(r"\s*<<<ACTION>>>[\s\S]*$", "", cleaned)
    return cleaned.strip()


async def _call_llm_non_streaming(
    system_prompt: str,
    messages: list[dict],
) -> str:
    """Non-streaming LLM call. Returns the full text response."""
    settings = get_settings()
    if not settings.openrouter_api_key:
        raise RuntimeError("OPENROUTER_API_KEY not configured")

    api_messages = [{"role": "system", "content": system_prompt}]
    api_messages.extend(messages)

    request_body: dict = {
        "model": settings.generation_model,
        "messages": api_messages,
        "max_tokens": 4096,
        "temperature": 0.7,
    }

    async with httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=10.0)) as client:
        resp = await client.post(
            OPENROUTER_CHAT_URL,
            headers={
                "Authorization": f"Bearer {settings.openrouter_api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://app.vopa.io",
                "X-Title": "VOPA Editor Agent",
            },
            json=request_body,
        )
        if resp.status_code != 200:
            logger.error("OpenRouter non-streaming error %d: %s", resp.status_code, resp.text[:500])
            raise RuntimeError(f"LLM error ({resp.status_code})")

        data = resp.json()
        choices = data.get("choices", [])
        if not choices:
            raise RuntimeError("No choices in LLM response")
        return choices[0].get("message", {}).get("content", "") or ""


async def _handle_editor_message(
    db: AsyncSession,
    session: ChatSession,
    user_message: str,
    document_context: str,
    active_section: str | None,
    project,
    doc_summaries: list[dict],
    kg_summary: str,
    doc_ids: list[str],
) -> AsyncGenerator[str, None]:
    """Handle editor-mode chat with prompt-based tool calling.

    Flow:
    1. Call LLM (non-streaming) with editor prompt → LLM outputs <<<ACTION>>> blocks
    2. Parse action blocks from the response
    3. Execute each action server-side (generate_block for add_block)
    4. Stream the conversational part of the response to the client
    5. Send executed_actions in the final SSE metadata
    """
    from backend.services.content_generator import generate_block

    history = await _load_message_history(db, session.id)
    history.append({"role": "user", "content": user_message})

    base_prompt = _build_general_system_prompt(
        project_title=project.title,
        doc_summaries=doc_summaries,
        kg_summary=kg_summary,
    )
    system_prompt = _build_editor_system_prompt(base_prompt, document_context, active_section)

    # Step 1: Call LLM (non-streaming) to get action blocks + text
    try:
        llm_response = await _call_llm_non_streaming(system_prompt, history)
    except Exception as e:
        logger.error("Editor LLM call failed: %s", e)
        error_msg = "Mi dispiace, c'è stato un errore. Riprova."
        yield json.dumps({"token": error_msg})
        yield json.dumps({"done": True, "message_type": "text", "metadata": {}})
        return

    # Step 2: Parse action blocks from the response
    parsed_actions = _parse_action_blocks(llm_response)
    text_content = _strip_action_blocks(llm_response)
    executed_actions: list[dict] = []

    # Step 3: Execute each action server-side
    for action in parsed_actions:
        action_type = action.get("action", "")

        if action_type == "add_block":
            try:
                # Load material config for tone/audience
                material_config = None
                try:
                    stmt = (
                        select(Material)
                        .where(Material.project_id == session.project_id)
                        .order_by(Material.created_at.desc())
                    )
                    result = await db.execute(stmt)
                    mat = result.scalars().first()
                    if mat:
                        material_config = mat.config
                except Exception:
                    pass

                block = await generate_block(
                    block_type=action.get("block_type", "paragraph"),
                    instructions=action.get("instructions", ""),
                    section_context=action.get("instructions", ""),
                    document_summary=document_context,
                    material_config=material_config,
                    kg_summary=kg_summary,
                )

                executed_actions.append(
                    {
                        "action": "add_block",
                        "block": block,
                        "block_type": action.get("block_type"),
                        "after_section": action.get("after_section"),
                    }
                )
                logger.info(
                    "Editor agent: generated %s block for section '%s'",
                    action.get("block_type"),
                    action.get("after_section"),
                )
            except Exception as e:
                logger.error("add_block execution failed: %s", e, exc_info=True)

        elif action_type == "rewrite_block":
            executed_actions.append(
                {
                    "action": "rewrite_block",
                    "section_title": action.get("section_title", ""),
                    "instructions": action.get("instructions", ""),
                }
            )

    # Step 4: Stream the conversational text to the client
    if text_content:
        words = text_content.split(" ")
        chunk_size = 3
        for i in range(0, len(words), chunk_size):
            chunk = " ".join(words[i : i + chunk_size])
            if i > 0:
                chunk = " " + chunk
            yield json.dumps({"token": chunk})
            await asyncio.sleep(0.02)

    # Save to DB
    clean_response = text_content.strip() if text_content else ""
    message_type = "editor_action" if executed_actions else "text"

    assistant_msg = ChatMessage(
        session_id=session.id,
        role="assistant",
        content=clean_response,
        message_type=message_type,
    )
    metadata: dict = {}
    if executed_actions:
        metadata["executed_actions"] = executed_actions
    if metadata:
        assistant_msg.metadata_ = metadata
    db.add(assistant_msg)
    session.message_count = (session.message_count or 0) + 1
    session.last_message_at = datetime.now(UTC)

    await _maybe_generate_project_title(db, session, user_message, clean_response)
    await db.commit()

    yield json.dumps(
        {
            "done": True,
            "message_type": message_type,
            "metadata": metadata,
        }
    )


def determine_message_type(ai_response: str) -> str:
    """Determine the message_type based on AI response content."""
    if "<config_proposal>" in ai_response:
        return "config_proposal"
    if "<structure_proposal>" in ai_response:
        return "structure_proposal"
    return "text"


# ---------------------------------------------------------------------------
# OpenRouter streaming call
# ---------------------------------------------------------------------------

OPENROUTER_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"


async def stream_llm_response(
    system_prompt: str,
    messages: list[dict],
) -> AsyncGenerator[str, None]:
    """Stream tokens from Claude via OpenRouter.

    Yields individual content deltas (text chunks).
    """
    settings = get_settings()
    if not settings.openrouter_api_key:
        yield "⚠️ OpenRouter API key not configured. Please set OPENROUTER_API_KEY."
        return

    api_messages = [{"role": "system", "content": system_prompt}]
    api_messages.extend(messages)

    request_body: dict = {
        "model": settings.generation_model,
        "messages": api_messages,
        "stream": True,
        "max_tokens": 4096,
        "temperature": 0.7,
    }

    async with httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=10.0)) as client:
        async with client.stream(
            "POST",
            OPENROUTER_CHAT_URL,
            headers={
                "Authorization": f"Bearer {settings.openrouter_api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://app.vopa.io",
                "X-Title": "VOPA",
            },
            json=request_body,
        ) as resp:
            if resp.status_code != 200:
                body = await resp.aread()
                logger.error("OpenRouter error %d: %s", resp.status_code, body[:500])
                yield f"⚠️ LLM error ({resp.status_code}). Please try again."
                return

            async for line in resp.aiter_lines():
                if not line.startswith("data: "):
                    continue
                data = line[6:]
                if data.strip() == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                    choices = chunk.get("choices", [])
                    if not choices:
                        continue
                    delta = choices[0].get("delta", {})

                    content = delta.get("content", "")
                    if content:
                        yield content
                except (json.JSONDecodeError, IndexError, KeyError):
                    continue


# ---------------------------------------------------------------------------
# Auto-generate project title from first conversation exchange
# ---------------------------------------------------------------------------


async def _maybe_generate_project_title(
    db: AsyncSession,
    session: ChatSession,
    user_message: str,
    ai_response: str,
) -> None:
    """After the first AI response, generate a short title for the project.

    Fire-and-forget: errors are logged but never propagated.
    Only triggers when message_count <= 3 (first exchange).
    """
    if (session.message_count or 0) > 3:
        return

    try:
        project = await db.get(Project, session.project_id)
        if not project:
            return

        # Only update if title looks like the default or the raw user prompt
        title_lower = (project.title or "").lower().strip()
        if title_lower and title_lower != "nuovo progetto" and len(title_lower) > 40:
            return  # Already has a meaningful title

        settings = get_settings()
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {settings.openrouter_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": "anthropic/claude-haiku-4.5",
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "Genera un titolo breve (massimo 8 parole) che descriva "
                                "il progetto di formazione. Il titolo deve essere specifico "
                                "e distinguibile. Rispondi SOLO con il titolo, nient'altro. "
                                "Non usare virgolette."
                            ),
                        },
                        {"role": "user", "content": user_message},
                        {"role": "assistant", "content": ai_response[:500]},
                    ],
                    "temperature": 0.3,
                    "max_tokens": 50,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            title = (
                data.get("choices", [{}])[0]
                .get("message", {})
                .get("content", "")
                .strip()
                .strip('"')
                .strip("'")
            )
            if title and len(title) > 2:
                project.title = title[:200]
                logger.info("Auto-generated project title: %r", title)
    except Exception:
        logger.debug("Failed to auto-generate project title", exc_info=True)


# ---------------------------------------------------------------------------
# Main chat handler
# ---------------------------------------------------------------------------


async def handle_message(
    db: AsyncSession,
    session: ChatSession,
    user_message: str,
    document_context: str | None = None,
    active_section: str | None = None,
) -> AsyncGenerator[str, None]:
    """Process a user message — routes to the right handler by session type.

    Yields SSE frames: {"token": "..."} for each chunk,
    then {"done": true, "message_type": "...", "metadata": {...}} at the end.
    """
    if session.session_type == "general":
        async for frame in _handle_general_message(
            db,
            session,
            user_message,
            document_context=document_context,
            active_section=active_section,
        ):
            yield frame
    else:
        async for frame in _handle_configuration_message(
            db,
            session,
            user_message,
            document_context=document_context,
            active_section=active_section,
        ):
            yield frame


# ---------------------------------------------------------------------------
# General chat — GraphRAG-SDK (LLM navigates the KG autonomously)
# ---------------------------------------------------------------------------


async def _handle_general_message(
    db: AsyncSession,
    session: ChatSession,
    user_message: str,
    document_context: str | None = None,
    active_section: str | None = None,
) -> AsyncGenerator[str, None]:
    """Handle general Q&A using GraphRAG-SDK for KG navigation.

    When document_context is provided (editor mode), delegates to the
    tool-use editor agent for contextual block generation.
    """
    project, doc_summaries, kg_summary, doc_ids = await _get_project_context(db, session.project_id)

    if document_context:
        # Editor mode: delegate to tool-use editor agent
        async for frame in _handle_editor_message(
            db,
            session,
            user_message,
            document_context=document_context,
            active_section=active_section,
            project=project,
            doc_summaries=doc_summaries,
            kg_summary=kg_summary,
            doc_ids=doc_ids,
        ):
            yield frame
    else:
        # Standard path: GraphRAG-SDK
        graph_names = [f"kg_{did}" for did in doc_ids]
        response = await query_kg(graph_names, user_message)

        if not response:
            response = (
                "Non ho trovato informazioni rilevanti nel Knowledge Graph per questa domanda."
            )

        words = response.split(" ")
        chunk_size = 3
        for i in range(0, len(words), chunk_size):
            chunk = " ".join(words[i : i + chunk_size])
            if i > 0:
                chunk = " " + chunk
            yield json.dumps({"token": chunk})
            await asyncio.sleep(0.02)

        assistant_msg = ChatMessage(
            session_id=session.id,
            role="assistant",
            content=response,
            message_type="text",
        )
        db.add(assistant_msg)
        session.message_count = (session.message_count or 0) + 1
        session.last_message_at = datetime.now(UTC)

        await _maybe_generate_project_title(db, session, user_message, response)
        await db.commit()

        yield json.dumps({"done": True, "message_type": "text", "metadata": {}})


# ---------------------------------------------------------------------------
# Configuration chat — existing LLM streaming + config state machine
# ---------------------------------------------------------------------------


async def _handle_configuration_message(
    db: AsyncSession,
    session: ChatSession,
    user_message: str,
    document_context: str | None = None,
    active_section: str | None = None,
) -> AsyncGenerator[str, None]:
    """Handle configuration chat — instructional designer flow."""
    project, doc_summaries, kg_summary, doc_ids = await _get_project_context(db, session.project_id)

    # Build message history (KG context already in system prompt for config chat)
    history = await _load_message_history(db, session.id)

    # Deep copy to ensure SQLAlchemy detects JSONB mutations
    import copy

    config_state = copy.deepcopy(session.config_state or {})

    system_prompt = _build_configuration_system_prompt(
        project_title=project.title,
        doc_summaries=doc_summaries,
        kg_summary=kg_summary,
        config_state=config_state,
    )

    # Editor mode: delegate to tool-use editor agent
    if document_context:
        async for frame in _handle_editor_message(
            db,
            session,
            user_message,
            document_context=document_context,
            active_section=active_section,
            project=project,
            doc_summaries=doc_summaries,
            kg_summary=kg_summary,
            doc_ids=doc_ids,
        ):
            yield frame
        return

    # Stream LLM tokens directly — tag filtering happens on the frontend
    raw_response = ""
    async for token in stream_llm_response(system_prompt, history):
        raw_response += token
        yield json.dumps({"token": token})

    raw_response = raw_response.strip()

    # Parse structured tags from raw response
    message_type = determine_message_type(raw_response)
    parsed_options = extract_options(raw_response)

    # Clean response for DB: strip :::OPTIONS:::, <thinking> tags
    import re

    clean_response = re.sub(
        r"\s*<thinking>.*?</thinking>\s*",
        "",
        raw_response,
        flags=re.DOTALL,
    )
    clean_response = re.sub(
        r"\s*:::OPTIONS:::.*?:::END_OPTIONS:::\s*",
        "",
        clean_response,
        flags=re.DOTALL,
    )

    # Save assistant message to DB (clean text only)
    assistant_msg = ChatMessage(
        session_id=session.id,
        role="assistant",
        content=clean_response,
        message_type=message_type,
    )
    db.add(assistant_msg)
    session.message_count = (session.message_count or 0) + 1
    session.last_message_at = datetime.now(UTC)

    # Auto-generate project title from first exchange
    await _maybe_generate_project_title(db, session, user_message, clean_response)

    # Update config state
    metadata: dict = {}

    config_update = extract_config_updates(raw_response)
    structure_update = extract_structure_proposal(raw_response)

    if config_update:
        # AI proposed a complete config
        config_state["current_config"] = config_update
        # Infer material_type: explicit field, or heuristic from config keys
        mt = (
            config_update.get("material_type")
            or config_update.get("project_type")
            or config_state.get("material_type")
        )
        if not mt:
            # Infer from config keys
            if any(
                k in config_update
                for k in (
                    "flashcard_count",
                    "card_count",
                    "flashcard_format",
                    "total_flashcards",
                    "flashcard_structure",
                )
            ):
                mt = "flashcards"
            elif any(k in config_update for k in ("question_count", "question_types")):
                mt = "quiz"
            elif any(k in config_update for k in ("slide_count", "slides_per_section")):
                mt = "slides"
            elif any(k in config_update for k in ("root_topics", "map_depth")):
                mt = "map"
            elif any(k in config_update for k in ("checklist_items", "granularity")):
                mt = "checklist"
            else:
                mt = "course"  # safe default
        config_state["material_type"] = mt
        # Mark all proposed fields as collected
        collected = config_state.get("collected", {})
        for key, value in config_update.items():
            if key != "material_type" and value is not None:
                collected[key] = value
        config_state["collected"] = collected
        config_state["pending_questions"] = compute_pending_fields(config_state)
        metadata["proposed_config"] = config_update

        # If all fields collected, mark config as ready
        if not config_state["pending_questions"]:
            session.config_status = "ready"

    if structure_update:
        metadata["proposed_structure"] = structure_update

    if parsed_options:
        metadata["options"] = parsed_options

    session.config_state = config_state
    # Store metadata on the message
    assistant_msg.metadata_ = metadata

    await db.commit()

    # Final SSE frame with completion info
    yield json.dumps(
        {
            "done": True,
            "message_type": message_type,
            "metadata": metadata,
        }
    )
