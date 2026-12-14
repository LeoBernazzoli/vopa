"""Content Generator — LLM-based module content production.

Sequential generation for courses (narrative continuity), parallel-capable
for other material types (quiz, slides, flashcards).

Each module receives:
  - KG entities + chunk text (RAG context)
  - Gagné's 9 Events template
  - Previous module summaries (sequential only)
  - Transition hints from Structure Builder

Pipeline resilience:
  - Each completed module saved to DB immediately (progressive save)
  - Retry with exponential backoff on LLM failure
  - Resume from last completed module (never re-generates)
  - Progress published via Redis Pub/Sub for SSE
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid

import httpx
import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import get_settings
from backend.models.material import Material, MaterialModule
from backend.models.project import ProjectDocument
from backend.services.sse import publish_material_progress
from backend.services.versioning import create_version

logger = logging.getLogger(__name__)

OPENROUTER_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"

# Retry config
MAX_RETRIES = 3
RETRY_DELAYS = [5, 15, 45]  # seconds — exponential backoff

# Gagné's 9 Events template (instructional design)
GAGNE_TEMPLATE = """Structure your module content following Gagné's 9 Events of Instruction:

1. **Gain Attention** — Start with a hook: a surprising fact, provocative question, or real-world scenario related to the topic.
2. **State Objectives** — Clearly state what the learner will be able to do after this module.
3. **Recall Prior Knowledge** — {recall_section}
4. **Present Content** — Deliver the core material. Explain each concept clearly with definitions, examples, and analogies.
5. **Provide Guidance** — Offer tips, mnemonics, common mistakes to avoid, and best practices.
6. **Elicit Performance** — Include a brief exercise, reflection question, or scenario for the learner to apply what they've learned.
7. **Provide Feedback** — After the exercise, explain the expected answer and why.
8. **Assess Performance** — Include 2-3 knowledge check questions.
9. **Enhance Transfer** — Connect the concepts to real-world applications and preview what comes next."""


# ---------------------------------------------------------------------------
# Director Agent — pedagogical planning for all modules
# ---------------------------------------------------------------------------

DIRECTOR_SYSTEM_PROMPT = """You are the Director, an expert instructional designer for the VOPA e-learning platform.
Your job is to plan the pedagogical strategy for an entire course, producing a detailed teaching brief for each module.

You see the full picture: all chapters, all knowledge graph entities, all relationships, and the learner profile.
You decide WHAT to teach in each module, at what Bloom level, in what order, with what examples and exercises.

Output ONLY valid JSON — no markdown fences, no commentary."""


def _build_director_user_prompt(
    module_specs: list[dict],
    entities_raw: list[dict],
    relations_raw: list[dict],
    config: dict,
) -> str:
    """Build the user message for the Director LLM call."""
    audience = config.get("audience", "professionals")
    tone = config.get("tone_profile", "professional, clear, engaging")
    level = config.get("level", "intermediate")
    language = config.get("language", "Italian")

    # Chapters summary
    chapters_text = ""
    for i, spec in enumerate(module_specs):
        objectives = spec.get("learning_objectives", [])
        obj_str = "; ".join(objectives) if objectives else "N/A"
        chapters_text += (
            f'\n{i + 1}. "{spec.get("title", f"Module {i + 1}")}"'
            f"\n   Entities: {', '.join(spec.get('entities', [])[:10])}"
            f"\n   Learning objectives: {obj_str}"
        )

    # Top entities (by relation_count or alphabetical, max 80)
    top_entities = sorted(entities_raw, key=lambda e: -e.get("relation_count", 0))[:80]
    entities_text = "\n".join(
        f"- {e['name']} ({e.get('type', 'concept')}): {e.get('definition', 'N/A')[:120]}"
        for e in top_entities
    )

    # Top relations (max 40)
    relations_text = "\n".join(
        f"- {r['source']} —[{r.get('type', 'related')}]→ {r['target']}" for r in relations_raw[:40]
    )

    return f"""## Course Configuration
- Audience: {audience}
- Tone: {tone}
- Level: {level}
- Language: {language}
- Total modules: {len(module_specs)}

## Chapters
{chapters_text}

## Knowledge Graph — Top Entities ({len(top_entities)})
{entities_text}

## Knowledge Graph — Top Relations ({min(len(relations_raw), 40)})
{relations_text}

## Your Task
For EACH module (in order), produce a teaching brief. Output a JSON object:
{{
  "modules": [
    {{
      "order_index": 0,
      "bloom_level": "apply",
      "teaching_brief": "Start with X as hook because the audience cares about Y...",
      "key_concepts_order": ["entity1", "entity2"],
      "examples_to_use": ["Case X", "Scenario Y"],
      "cross_module_links": "Prepares Module 3 where Z will be deepened",
      "exercises": ["Given X, what would happen if Y?"],
      "common_mistakes": ["Confusing X with Y"]
    }}
  ]
}}

Rules:
- Vary bloom_level across modules (don't set everything to "understand")
- key_concepts_order: the sequence in which concepts should appear in the module
- examples_to_use: concrete, domain-specific examples (not generic)
- exercises: thought-provoking, aligned with bloom_level
- cross_module_links: how this module connects to others (forward AND backward references)
- common_mistakes: real mistakes learners make with these concepts
- Write teaching_brief in {language}"""


async def _run_director(
    module_specs: list[dict],
    entities_raw: list[dict],
    relations_raw: list[dict],
    config: dict,
) -> list[dict]:
    """Run the Director agent: one Sonnet 4.6 call that produces briefs for all modules.

    Returns list of brief dicts, one per module (ordered by order_index).
    """
    user_prompt = _build_director_user_prompt(
        module_specs,
        entities_raw,
        relations_raw,
        config,
    )

    response = await _call_llm(
        system_prompt=DIRECTOR_SYSTEM_PROMPT,
        user_message=user_prompt,
        temperature=0.3,
        max_tokens=8192,
    )

    # Parse JSON from response (strip markdown fences if present)
    text = response.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text[3:]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        logger.warning("Director returned invalid JSON, attempting recovery")
        # Try to find JSON object in the response
        start = text.find("{")
        end = text.rfind("}") + 1
        if start >= 0 and end > start:
            data = json.loads(text[start:end])
        else:
            raise RuntimeError(f"Director returned unparseable response: {text[:300]}")

    briefs = data.get("modules", [])
    if not briefs:
        raise RuntimeError("Director returned empty modules list")

    # Index by order_index for quick lookup
    return sorted(briefs, key=lambda b: b.get("order_index", 0))


def _build_recall_section(review_entities: list[str], previous_summaries: list[dict]) -> str:
    """Build the 'Recall Prior Knowledge' section for Gagné Event 3."""
    if not review_entities and not previous_summaries:
        return "This is the first module — briefly introduce the foundational concepts."

    parts = []
    if review_entities:
        entities_str = ", ".join(f"'{e}'" for e in review_entities[:3])
        parts.append(f"Review these concepts from earlier: {entities_str}.")
    if previous_summaries:
        last = previous_summaries[-1]
        parts.append(
            f"Connect to the previous module '{last['title']}' — "
            f"remind the learner of: {last['summary'][:200]}"
        )
    return " ".join(parts)


# ---------------------------------------------------------------------------
# Researcher Agent — code fetch + LLM organizer
# ---------------------------------------------------------------------------

RESEARCHER_SYSTEM_PROMPT = """You are the Researcher, a knowledge organizer for the VOPA e-learning platform.
You receive raw data from a Knowledge Graph (entities, relations, source text) and a Director's teaching brief.
Your job is to SELECT, FILTER, and ORGANIZE the relevant information for the Writer.

You understand semantic meaning. If the brief says "cover the influence of X on Y",
you find related entities even without exact keyword matches, because you UNDERSTAND the relationships.

Output ONLY valid JSON — no markdown fences, no commentary."""


async def _research_module_data(
    document_ids: list[uuid.UUID],
    module_spec: dict,
    director_brief: dict | None,
) -> dict:
    """Researcher agent: fetch raw KG data, then use LLM to organize for Writer.

    Phase 1 — Code fetch (wide net): all entities mapped to module + relations + RAG chunks
    Phase 2 — Sonnet 4.6 organizer: filters and structures data based on Director's brief

    Returns a data_package dict for the Writer.
    """
    from backend.services.falkordb import (
        get_chunks_by_ids,
        get_entity_evidence,
        get_image_evidence,
    )
    from backend.services.graphrag import query_kg

    entity_names = module_spec.get("entities", [])
    chunk_ids = module_spec.get("focus_entity_ids", [])
    graph_names = [f"kg_{doc_id}" for doc_id in document_ids]

    # Phase 1: Code fetch (wide net) — parallel
    # GraphRAG query based on Director's brief (semantic, not generic)
    if director_brief and director_brief.get("teaching_brief"):
        graphrag_question = director_brief["teaching_brief"][:500]
    elif entity_names:
        graphrag_question = (
            f"Fornisci informazioni dettagliate su: {', '.join(entity_names[:10])}. "
            "Includi definizioni, relazioni con altri concetti, e contesto rilevante."
        )
    else:
        graphrag_question = ""

    tasks = [
        asyncio.to_thread(get_chunks_by_ids, graph_names, chunk_ids),
        asyncio.to_thread(get_entity_evidence, graph_names, entity_names),
        asyncio.to_thread(get_image_evidence, graph_names, entity_names),
    ]
    if graphrag_question:
        tasks.append(query_kg(graph_names, graphrag_question))

    results = await asyncio.gather(*tasks, return_exceptions=True)

    chunks = results[0] if not isinstance(results[0], Exception) else []
    evidence = results[1] if not isinstance(results[1], Exception) else []
    image_evidence = results[2] if not isinstance(results[2], Exception) else []
    if image_evidence:
        image_evidence = sorted(
            image_evidence,
            key=lambda x: (
                bool(x.get("decorative_candidate", False)),
                -(x.get("confidence") or 0.0),
            ),
        )
    graphrag_insight = (
        results[3] if len(results) > 3 and not isinstance(results[3], Exception) else ""
    )

    # Phase 2: LLM organizer — structure raw data based on brief
    if not director_brief:
        # No Director brief (legacy path) — return raw data as-is
        return _format_raw_data_package(
            entity_names, chunks, evidence, image_evidence, graphrag_insight
        )

    # Build raw data dump for the LLM organizer
    raw_chunks_text = ""
    seen_texts: set[str] = set()
    for chunk in chunks[:15]:
        text = chunk["text"].strip()
        if text and text not in seen_texts:
            seen_texts.add(text)
            raw_chunks_text += f"\n[Page {chunk.get('page', '?')}] {text}\n"

    raw_evidence_text = ""
    for ev in evidence[:25]:
        raw_evidence_text += (
            f"\n- {ev['entity']} —[{ev['relation_type']}]→ {ev['related_entity']}"
            + (f': "{ev["evidence_text"][:200]}"' if ev.get("evidence_text") else "")
        )

    raw_image_evidence_text = ""
    for img_ev in image_evidence[:25]:
        snippet = (img_ev.get("description") or img_ev.get("ocr_text") or "").strip()
        raw_image_evidence_text += (
            f"\n- {img_ev['entity']} <-[{img_ev.get('relation_type', 'ILLUSTRATES')}] "
            f"Image(page={img_ev.get('page', '?')}, type={img_ev.get('visual_type', 'other')})"
            + (f': "{snippet[:200]}"' if snippet else "")
        )

    organizer_prompt = f"""## Director's Brief
{json.dumps(director_brief, ensure_ascii=False, indent=2)}

## Raw Source Text
{raw_chunks_text[:8000]}

## Entity Relations
{raw_evidence_text[:3000]}

## Image Evidence
{raw_image_evidence_text[:3000] if raw_image_evidence_text else "N/A"}

## GraphRAG Insight
{graphrag_insight[:2000] if graphrag_insight else "N/A"}

## Your Task
Organize this data into a structured package for the Writer. Output JSON:
{{
  "concepts": [
    {{
      "name": "Entity X",
      "type": "process",
      "definition": "...",
      "related_to": [{{"name": "Y", "relation": "prerequisite", "evidence": "..."}}],
      "source_text": "relevant text from source..."
    }}
  ],
  "additional_context": "any insight from GraphRAG that adds value",
  "suggested_additions": ["concept Z is relevant but not in the brief — suggest including it"]
}}

Rules:
- Order concepts following Director's key_concepts_order
- Include ONLY relevant data — discard noise
- source_text: actual text from the source documents (not invented)
- If the brief mentions a concept not in the raw data, note it in suggested_additions
- Keep definitions concise but accurate"""

    try:
        response = await _call_llm(
            system_prompt=RESEARCHER_SYSTEM_PROMPT,
            user_message=organizer_prompt,
            temperature=0.2,
            max_tokens=4096,
        )

        text = response.strip()
        if text.startswith("```"):
            text = text.split("\n", 1)[1] if "\n" in text else text[3:]
            if text.endswith("```"):
                text = text[:-3]
            text = text.strip()

        try:
            data_package = json.loads(text)
        except json.JSONDecodeError:
            start = text.find("{")
            end = text.rfind("}") + 1
            if start >= 0 and end > start:
                data_package = json.loads(text[start:end])
            else:
                logger.warning("Researcher returned invalid JSON, falling back to raw data")
                return _format_raw_data_package(
                    entity_names, chunks, evidence, image_evidence, graphrag_insight
                )

        return data_package

    except Exception as exc:
        logger.warning("Researcher LLM failed (%s), falling back to raw data", exc)
        return _format_raw_data_package(
            entity_names, chunks, evidence, image_evidence, graphrag_insight
        )


def _format_raw_data_package(
    entity_names: list[str],
    chunks: list[dict],
    evidence: list[dict],
    image_evidence: list[dict],
    graphrag_insight: str,
) -> dict:
    """Format raw KG data into a data_package dict (fallback when no Director brief)."""
    concepts = []
    for name in entity_names:
        related = [
            {
                "name": ev["related_entity"],
                "relation": ev["relation_type"],
                "evidence": ev.get("evidence_text", "")[:200],
            }
            for ev in evidence
            if ev["entity"] == name
        ]
        concepts.append(
            {
                "name": name,
                "type": "concept",
                "definition": "",
                "related_to": related,
                "source_text": "",
            }
        )

    # Add source texts to concepts from chunks
    for chunk in chunks[:15]:
        text = chunk["text"].strip()
        if not text:
            continue
        text_lower = text.lower()
        for concept in concepts:
            if concept["name"].lower() in text_lower and not concept["source_text"]:
                concept["source_text"] = text[:500]

    image_context = []
    for item in image_evidence[:20]:
        snippet = (item.get("description") or item.get("ocr_text") or "").strip()
        if not snippet:
            continue
        image_context.append(
            f"{item['entity']} (page {item.get('page', '?')}, {item.get('visual_type', 'other')}): {snippet[:180]}"
        )

    additional_context = graphrag_insight[:2000] if graphrag_insight else ""
    if image_context:
        additional_context = (
            additional_context
            + ("\n\n" if additional_context else "")
            + "Image evidence:\n"
            + "\n".join(f"- {line}" for line in image_context)
        )[:2000]

    return {
        "concepts": concepts,
        "additional_context": additional_context,
        "suggested_additions": [],
    }


# ---------------------------------------------------------------------------
# System prompt builders
# ---------------------------------------------------------------------------


def _build_writer_system_prompt(
    material: Material,
    module_spec: dict,
    kg_context: str,
    previous_summaries: list[dict],
    is_last_module: bool,
    total_modules: int,
    director_brief: dict | None = None,
    data_package: dict | None = None,
) -> str:
    """Build the system prompt for the content writer LLM.

    When Director brief + Researcher data_package are available, uses structured
    pedagogical instructions. Falls back to legacy KG context otherwise.
    """
    config = material.config or {}
    tone = config.get("tone_profile", "professional, clear, engaging")
    audience = config.get("audience", "professionals")
    language = config.get("language", "Italian")
    material_type = material.material_type

    entities = module_spec.get("entities", [])
    new_entities = module_spec.get("new_entities", [])
    review_entities = module_spec.get("review_entities", [])
    bloom_target = module_spec.get("bloom_target", "understand")
    transition_hints = module_spec.get("transition_hints", [])
    duration = module_spec.get("estimated_duration_min", 8)
    module_index = module_spec.get("order_index", 0)

    # Use Director's bloom_level if available
    if director_brief:
        bloom_target = director_brief.get("bloom_level", bloom_target)

    recall_section = _build_recall_section(review_entities, previous_summaries)
    gagne = GAGNE_TEMPLATE.format(recall_section=recall_section)

    # Previous module context (for narrative continuity)
    prev_context = ""
    if previous_summaries:
        prev_lines = []
        for ps in previous_summaries:
            prev_lines.append(
                f'  - Module {ps["order_index"] + 1} "{ps["title"]}": {ps["summary"]}'
            )
        prev_context = (
            "## Previous Modules\n"
            "The learner has already studied:\n"
            + "\n".join(prev_lines)
            + "\n\nYou MUST reference previous modules naturally "
            "(e.g., 'As we saw in Module X...', 'Building on the concept of...'). "
            "Never repeat information already covered."
        )

    # Transition hints from structure builder
    hints_section = ""
    if transition_hints:
        hints_section = "## Transition Hints\n" + "\n".join(f"- {h}" for h in transition_hints)

    # Last module wrap-up
    wrapup_section = ""
    if is_last_module and total_modules > 1:
        wrapup_section = (
            "\n## Final Module Instructions\n"
            "This is the LAST module of the course. After the main content:\n"
            "- Add a comprehensive 'Course Recap' section summarizing all modules.\n"
            "- Highlight the key takeaways from the entire learning journey.\n"
            "- End with actionable next steps and further learning resources."
        )

    # --- Director brief + Researcher data package (new path) ---
    director_section = ""
    source_section = ""

    if director_brief and data_package:
        # Director's pedagogical instructions
        director_section = f"""## Director's Brief
{director_brief.get("teaching_brief", "")}

### Concept Presentation Order
{", ".join(director_brief.get("key_concepts_order", entities))}

### Examples to Use
{chr(10).join("- " + ex for ex in director_brief.get("examples_to_use", []))}

### Exercises
{chr(10).join("- " + ex for ex in director_brief.get("exercises", []))}

### Common Mistakes
{chr(10).join("- " + m for m in director_brief.get("common_mistakes", []))}

### Cross-Module Connections
{director_brief.get("cross_module_links", "N/A")}"""

        # Researcher's organized data
        concepts = data_package.get("concepts", [])
        concepts_text = ""
        for i, concept in enumerate(concepts, 1):
            relations = concept.get("related_to", [])
            rel_lines = (
                "\n".join(
                    f"  → {r['name']} ({r.get('relation', 'related')}): "
                    f'"{r.get("evidence", "")[:200]}"'
                    for r in relations
                )
                if relations
                else "  (none)"
            )
            source = concept.get("source_text", "")[:500]
            concepts_text += f"""
### {i}. {concept["name"]} ({concept.get("type", "concept")})
Definition: {concept.get("definition", "N/A")}
Relations:
{rel_lines}
Source text: "{source}"
"""

        additional = data_package.get("additional_context", "")
        source_section = f"""## Concepts (in presentation order)
{concepts_text}

## Additional Context
{additional[:2000] if additional else "N/A"}"""

    else:
        # Legacy path: raw KG context
        source_section = f"""## Source Material (from documents)
Use the following verified source material as the factual basis for your content.
Do NOT invent facts — ground everything in this evidence.

{kg_context}"""

    return f"""You are an expert educational content writer for the VOPA platform.
You write high-quality, engaging e-learning content in {language}.
You do NOT search for information — you only write from what you're given.

## Your Personality
- Tone: {tone}
- Target audience: {audience}
- Bloom's taxonomy target: {bloom_target}
- Material type: {material_type}

## Module Information
- Module {module_index + 1} of {total_modules}: "{module_spec.get("title", "Untitled")}"
- Target duration: ~{duration} minutes of study
- Key concepts to cover: {", ".join(entities)}
- New concepts introduced: {", ".join(new_entities) if new_entities else "None (review module)"}
- Review concepts: {", ".join(review_entities) if review_entities else "None"}

{director_section}

{prev_context}

{hints_section}

## Content Structure
{gagne}

{wrapup_section}

{source_section}

## Output Format
Write the module content in Markdown format.
- Use ## for main sections (aligned with Gagné's events)
- Use ### for subsections
- Use **bold** for key terms when first introduced
- Use > for important callouts or tips
- Use numbered lists for processes/steps
- Use bullet lists for enumerations
- Include code blocks or tables where appropriate
- Target ~{duration * 150} words (approximately {duration} minutes of reading)

## Anti-patterns to AVOID
- Do NOT use filler phrases ("In this module we will learn...")
- Do NOT be generic — always anchor to specific concepts from the source material
- Do NOT use ChatGPT-style disclaimers ("As an AI...")
- Do NOT number sections with Gagné event numbers — use natural headings
- Do NOT repeat the same information in different phrasings
- Do NOT include quiz questions, multiple choice exercises, or assessment questions in the module content. Assessments are generated separately by the system as interactive elements. Focus only on teaching content."""


def _build_summary_prompt(module_title: str, content_md: str) -> str:
    """Prompt to generate a concise module summary for narrative continuity."""
    return f"""Summarize the following module content in 3-5 sentences.
Focus on: (1) key concepts taught, (2) main conclusions, (3) any exercises or scenarios used.
This summary will be given to the next module's writer for narrative continuity.

Module: "{module_title}"

Content:
{content_md[:6000]}

Write the summary in the SAME language as the content. Be concise and factual."""


# ---------------------------------------------------------------------------
# KG context assembly
# ---------------------------------------------------------------------------


async def _assemble_kg_context(
    document_ids: list[uuid.UUID],
    module_spec: dict,
) -> str:
    """Load relevant KG chunks, entity evidence, and GraphRAG insights for a module.

    Three data sources assembled in parallel:
      1. RAG chunks  — original document text (via chunk_ids)
      2. KG evidence — direct entity relationships
      3. GraphRAG    — LLM-navigated graph exploration (deeper connections)

    Returns formatted text for the system prompt.
    """
    from backend.services.falkordb import (
        get_chunks_by_ids,
        get_entity_evidence,
    )
    from backend.services.graphrag import query_kg

    entity_names = module_spec.get("entities", [])
    chunk_ids = module_spec.get("focus_entity_ids", [])
    graph_names = [f"kg_{doc_id}" for doc_id in document_ids]

    # Build a natural-language question for GraphRAG from the module's entities
    graphrag_question = (
        (
            f"Fornisci informazioni dettagliate su: {', '.join(entity_names[:10])}. "
            "Includi definizioni, relazioni con altri concetti, e contesto rilevante."
        )
        if entity_names
        else ""
    )

    # Run all three lookups in parallel
    tasks = [
        asyncio.to_thread(get_chunks_by_ids, graph_names, chunk_ids),
        asyncio.to_thread(get_entity_evidence, graph_names, entity_names),
    ]
    if graphrag_question:
        tasks.append(query_kg(graph_names, graphrag_question))

    results = await asyncio.gather(*tasks, return_exceptions=True)

    chunks = results[0] if not isinstance(results[0], Exception) else []
    evidence = results[1] if not isinstance(results[1], Exception) else []
    graphrag_insight = (
        results[2] if len(results) > 2 and not isinstance(results[2], Exception) else ""
    )

    parts: list[str] = []

    # 1. Source chunks (RAG text)
    if chunks:
        parts.append("### Source Text Excerpts")
        seen_texts: set[str] = set()
        for chunk in chunks[:15]:  # limit to 15 chunks for context window
            text = chunk["text"].strip()
            if text and text not in seen_texts:
                seen_texts.add(text)
                parts.append(f"[Page {chunk.get('page', '?')}] {text}")

    # 2. Entity evidence (relationship context)
    if evidence:
        parts.append("\n### Entity Relationships")
        for ev in evidence[:20]:
            parts.append(
                f"- {ev['entity']} —[{ev['relation_type']}]→ {ev['related_entity']}"
                + (f': "{ev["evidence_text"][:200]}"' if ev.get("evidence_text") else "")
            )

    # 3. GraphRAG deep exploration
    if graphrag_insight:
        parts.append("\n### Knowledge Graph Analysis")
        parts.append(graphrag_insight)

    if not parts:
        parts.append("No source material found for this module's entities.")

    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# LLM call with retry
# ---------------------------------------------------------------------------


async def _call_llm(
    system_prompt: str,
    user_message: str,
    *,
    temperature: float = 0.4,
    max_tokens: int = 8192,
    model: str | None = None,
) -> str:
    """Call OpenRouter LLM (non-streaming) with retry and exponential backoff.

    Returns the full response text.
    Raises RuntimeError after exhausting retries.
    """
    settings = get_settings()
    if not settings.openrouter_api_key:
        raise RuntimeError("OPENROUTER_API_KEY not configured")

    model = model or settings.generation_model

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message},
    ]

    last_error: Exception | None = None
    for attempt in range(MAX_RETRIES):
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(180.0, connect=10.0)) as client:
                resp = await client.post(
                    OPENROUTER_CHAT_URL,
                    headers={
                        "Authorization": f"Bearer {settings.openrouter_api_key}",
                        "Content-Type": "application/json",
                        "HTTP-Referer": "https://app.vopa.io",
                        "X-Title": "VOPA Content Generator",
                    },
                    json={
                        "model": model,
                        "messages": messages,
                        "max_tokens": max_tokens,
                        "temperature": temperature,
                    },
                )

                if resp.status_code == 200:
                    data = resp.json()
                    content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
                    if content:
                        return content
                    raise RuntimeError("Empty response from LLM")

                # Rate limit or server error — retry
                if resp.status_code in (429, 500, 502, 503):
                    last_error = RuntimeError(f"LLM returned {resp.status_code}: {resp.text[:300]}")
                    logger.warning(
                        "LLM error (attempt %d/%d): %d",
                        attempt + 1,
                        MAX_RETRIES,
                        resp.status_code,
                    )
                else:
                    raise RuntimeError(f"LLM error {resp.status_code}: {resp.text[:500]}")

        except httpx.TimeoutException as exc:
            last_error = exc
            logger.warning("LLM timeout (attempt %d/%d)", attempt + 1, MAX_RETRIES)
        except httpx.ConnectError as exc:
            last_error = exc
            logger.warning("LLM connect error (attempt %d/%d)", attempt + 1, MAX_RETRIES)

        # Exponential backoff
        if attempt < MAX_RETRIES - 1:
            delay = RETRY_DELAYS[min(attempt, len(RETRY_DELAYS) - 1)]
            logger.info("Retrying in %d seconds...", delay)
            await asyncio.sleep(delay)

    raise RuntimeError(f"LLM call failed after {MAX_RETRIES} attempts: {last_error}")


# ---------------------------------------------------------------------------
# Single module generation
# ---------------------------------------------------------------------------


async def _generate_module_content(
    db: AsyncSession,
    redis_conn: aioredis.Redis,
    material: Material,
    module: MaterialModule,
    module_spec: dict,
    document_ids: list[uuid.UUID],
    previous_summaries: list[dict],
    total_modules: int,
    director_brief: dict | None = None,
) -> dict:
    """Generate content for a single module using the 3-agent pipeline.

    1. Researcher: fetch + organize KG data based on Director's brief
    2. Writer: produce content from brief + data package

    Returns {"title": str, "summary": str, "order_index": int}.
    """
    is_last = module.order_index == total_modules - 1

    # Publish progress: starting this module
    await publish_material_progress(
        redis_conn,
        material.id,
        step="generating_module",
        progress=(module.order_index) / total_modules,
        message=f"Generating module {module.order_index + 1}/{total_modules}: {module.title}",
        current_module=module.order_index + 1,
        total_modules=total_modules,
    )

    # Researcher: fetch and organize data
    data_package = await _research_module_data(document_ids, module_spec, director_brief)

    # Assemble legacy KG context as fallback (used when no Director brief)
    kg_context = ""
    if not director_brief:
        kg_context = await _assemble_kg_context(document_ids, module_spec)

    # Build system prompt (Writer uses Director brief + Researcher data package)
    system_prompt = _build_writer_system_prompt(
        material=material,
        module_spec=module_spec,
        kg_context=kg_context,
        previous_summaries=previous_summaries,
        is_last_module=is_last,
        total_modules=total_modules,
        director_brief=director_brief,
        data_package=data_package,
    )

    # Writer: generate content
    start_time = time.monotonic()
    content_md = await _call_llm(
        system_prompt=system_prompt,
        user_message=(
            f"Write the complete content for module {module.order_index + 1}: "
            f'"{module.title}". Follow the structure and guidelines precisely.'
        ),
        temperature=0.4,
        max_tokens=8192,
    )
    gen_time = time.monotonic() - start_time
    logger.info(
        "Module %d content generated in %.1fs (%d chars)",
        module.order_index + 1,
        gen_time,
        len(content_md),
    )

    # Generate module summary for narrative continuity
    summary = await _call_llm(
        system_prompt="You are a concise summarizer.",
        user_message=_build_summary_prompt(module.title, content_md),
        temperature=0.2,
        max_tokens=512,
        model=get_settings().analysis_model,  # Haiku for cost savings
    )

    # Convert MD → HTML for primary storage
    from backend.services.assembler import _md_to_html

    content_html = _md_to_html(content_md)

    # Convert HTML → structured JSON for editor
    from backend.services.document_converter import html_to_document_json

    content_json = html_to_document_json(content_html)

    # Save to DB immediately (progressive save)
    module.content_md = content_md
    module.content_html = content_html
    module.content_json = content_json
    module.bloom_level = (
        director_brief.get("bloom_level") if director_brief else module_spec.get("bloom_target")
    )
    module.duration_minutes = module_spec.get("estimated_duration_min")
    module.source_entity_ids = module_spec.get("entities")
    module.source_chunk_ids = module_spec.get("focus_entity_ids")

    # Create version snapshot
    await create_version(
        db,
        module.id,
        source="ai",
        content_md=content_md,
        content_html=content_html,
        content_json=content_json,
        notes_md=module.notes_md,
    )

    await db.commit()

    # Publish progress: module completed
    await publish_material_progress(
        redis_conn,
        material.id,
        step="module_completed",
        progress=(module.order_index + 1) / total_modules,
        message=f"Module {module.order_index + 1}/{total_modules} complete: {module.title}",
        current_module=module.order_index + 1,
        total_modules=total_modules,
    )

    return {
        "order_index": module.order_index,
        "title": module.title,
        "summary": summary.strip(),
    }


# ---------------------------------------------------------------------------
# Module creation from structure
# ---------------------------------------------------------------------------


async def _ensure_modules_exist(
    db: AsyncSession,
    material: Material,
) -> list[MaterialModule]:
    """Create MaterialModule rows from proposed_structure if not already present.

    Returns modules ordered by order_index.
    """
    # Check for existing modules
    stmt = (
        select(MaterialModule)
        .where(MaterialModule.material_id == material.id)
        .order_by(MaterialModule.order_index)
    )
    result = await db.execute(stmt)
    existing = list(result.scalars().all())

    if existing:
        return existing

    # Create from proposed_structure
    structure = material.proposed_structure or {}
    module_specs = structure.get("modules", [])

    if not module_specs:
        raise RuntimeError("No module structure found — run Structure Builder first")

    modules = []
    for i, spec in enumerate(module_specs):
        order_idx = spec.get("order_index", spec.get("order", i))
        module = MaterialModule(
            material_id=material.id,
            order_index=order_idx,
            title=spec.get("title", f"Module {order_idx + 1}"),
            bloom_level=spec.get("bloom_target"),
            duration_minutes=spec.get("estimated_duration_min"),
            source_entity_ids=spec.get("entities"),
            source_chunk_ids=spec.get("focus_entity_ids"),
        )
        db.add(module)
        modules.append(module)

    await db.flush()  # get IDs assigned
    await db.commit()

    # Re-fetch to ensure all fields are populated
    result = await db.execute(
        select(MaterialModule)
        .where(MaterialModule.material_id == material.id)
        .order_by(MaterialModule.order_index)
    )
    return list(result.scalars().all())


# ---------------------------------------------------------------------------
# Public API — main entry point
# ---------------------------------------------------------------------------


async def generate_material(
    db: AsyncSession,
    redis_conn: aioredis.Redis,
    material_id: uuid.UUID,
) -> dict:
    """Generate all module content for a material.

    Course type: sequential generation for narrative continuity.
    Other types: can be parallelized (but sequential for now).

    Called by ARQ worker or directly from resume endpoint.
    Returns generation stats dict.
    """
    material = await db.get(Material, material_id)
    if material is None:
        raise ValueError(f"Material {material_id} not found")

    structure = material.proposed_structure or {}
    module_specs = structure.get("modules", [])
    if not module_specs:
        raise RuntimeError(f"Material {material_id} has no proposed structure")

    # Use user-selected documents if available, else all project documents
    if material.source_document_ids:
        document_ids = list(material.source_document_ids)
    else:
        stmt = select(ProjectDocument.document_id).where(
            ProjectDocument.project_id == material.project_id
        )
        result = await db.execute(stmt)
        document_ids = [row[0] for row in result.all()]

    # Ensure module DB rows exist
    modules = await _ensure_modules_exist(db, material)
    total_modules = len(modules)

    # Build spec lookup by order_index
    spec_by_index = {s["order_index"]: s for s in module_specs}

    # Update material status
    material.status = "generating"
    await db.commit()

    await publish_material_progress(
        redis_conn,
        material.id,
        step="generation_started",
        progress=0.0,
        message=f"Starting generation: {total_modules} modules",
        total_modules=total_modules,
    )

    # --- Director Agent: plan all modules before generating ---
    director_briefs: list[dict] = []
    director_brief_by_index: dict[int, dict] = {}

    try:
        # Load KG data for Director overview
        from backend.services.falkordb import get_entities, get_relations

        graph_names = [f"kg_{doc_id}" for doc_id in document_ids]
        entities_raw = await asyncio.to_thread(get_entities, graph_names)
        relations_raw = await asyncio.to_thread(get_relations, graph_names)

        await publish_material_progress(
            redis_conn,
            material.id,
            step="director_planning",
            progress=0.0,
            message="Director: planning pedagogical strategy for all modules...",
            total_modules=total_modules,
        )

        director_briefs = await _run_director(
            module_specs,
            entities_raw,
            relations_raw,
            material.config or {},
        )
        director_brief_by_index = {
            b.get("order_index", i): b for i, b in enumerate(director_briefs)
        }

        # Save Director plan in generation_stats
        material.generation_stats = {
            **(material.generation_stats or {}),
            "director_plan": director_briefs,
        }
        await db.commit()

        logger.info(
            "Director planned %d modules with varied Bloom levels: %s",
            len(director_briefs),
            [b.get("bloom_level", "?") for b in director_briefs],
        )

    except Exception as exc:
        logger.warning(
            "Director failed (%s), falling back to legacy pipeline",
            exc,
        )
        # Continue without Director — legacy behavior

    # Track summaries for sequential generation
    previous_summaries: list[dict] = []
    stats = {
        "modules_generated": 0,
        "modules_skipped": 0,
        "total_modules": total_modules,
        "errors": [],
    }
    start_time = time.monotonic()

    for module in modules:
        # Resume support: skip already completed modules
        if module.content_md and not module.content_md.strip() == "":
            logger.info("Skipping module %d (already has content)", module.order_index + 1)
            # Still need summary for narrative continuity
            previous_summaries.append(
                {
                    "order_index": module.order_index,
                    "title": module.title,
                    "summary": (module.content_md or "")[:500],
                }
            )
            stats["modules_skipped"] += 1

            await publish_material_progress(
                redis_conn,
                material.id,
                step="module_skipped",
                progress=(module.order_index + 1) / total_modules,
                message=f"Skipping module {module.order_index + 1} (already generated)",
                current_module=module.order_index + 1,
                total_modules=total_modules,
            )
            continue

        spec = spec_by_index.get(module.order_index, {})
        brief = director_brief_by_index.get(module.order_index)

        try:
            result_info = await _generate_module_content(
                db=db,
                redis_conn=redis_conn,
                material=material,
                module=module,
                module_spec=spec,
                document_ids=document_ids,
                previous_summaries=previous_summaries,
                total_modules=total_modules,
                director_brief=brief,
            )
            previous_summaries.append(result_info)
            stats["modules_generated"] += 1

        except Exception as exc:
            error_msg = f"Module {module.order_index + 1} failed: {exc}"
            logger.error(error_msg, exc_info=True)
            stats["errors"].append(error_msg)

            # Save error state — allow resume later
            material.status = "error"
            material.error_message = error_msg
            await db.commit()

            await publish_material_progress(
                redis_conn,
                material.id,
                step="error",
                progress=(module.order_index) / total_modules,
                message=error_msg,
                current_module=module.order_index + 1,
                total_modules=total_modules,
                done=True,
            )
            return stats

    # All modules completed
    total_time = time.monotonic() - start_time
    stats["total_time_seconds"] = round(total_time, 1)

    material.status = "ready"
    material.error_message = None
    material.generation_stats = stats
    await db.commit()

    await publish_material_progress(
        redis_conn,
        material.id,
        step="completed",
        progress=1.0,
        message=f"Generation complete: {stats['modules_generated']} modules in {total_time:.0f}s",
        total_modules=total_modules,
        done=True,
    )

    logger.info(
        "Material %s generation complete: %d modules in %.1fs",
        material_id,
        stats["modules_generated"],
        total_time,
    )

    return stats


# ---------------------------------------------------------------------------
# Single module regeneration (user-triggered)
# ---------------------------------------------------------------------------


async def regenerate_module(
    db: AsyncSession,
    redis_conn: aioredis.Redis,
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    instructions: str | None = None,
) -> dict:
    """Regenerate a single module using the Director+Researcher+Writer pipeline.

    When instructions are provided, the Director reads the current content + user
    instructions and produces a targeted editing brief. The Researcher fetches
    additional data if needed, and the Writer rewrites accordingly.

    Used when the user clicks 'Regenerate' or says "modifica il capitolo 3".
    Preserves narrative context from surrounding modules.
    """
    material = await db.get(Material, material_id)
    if material is None:
        raise ValueError(f"Material {material_id} not found")

    stmt = select(MaterialModule).where(
        MaterialModule.id == module_id,
        MaterialModule.material_id == material_id,
    )
    result = await db.execute(stmt)
    module = result.scalar_one_or_none()
    if module is None:
        raise ValueError(f"Module {module_id} not found")

    structure = material.proposed_structure or {}
    module_specs = structure.get("modules", [])
    spec_by_index = {s["order_index"]: s for s in module_specs}
    module_spec = spec_by_index.get(module.order_index, {})

    # Use user-selected documents if available, else all project documents
    if material.source_document_ids:
        document_ids = list(material.source_document_ids)
    else:
        doc_stmt = select(ProjectDocument.document_id).where(
            ProjectDocument.project_id == material.project_id
        )
        doc_result = await db.execute(doc_stmt)
        document_ids = [row[0] for row in doc_result.all()]

    # Load all modules for context
    all_modules_stmt = (
        select(MaterialModule)
        .where(MaterialModule.material_id == material_id)
        .order_by(MaterialModule.order_index)
    )
    all_result = await db.execute(all_modules_stmt)
    all_modules = list(all_result.scalars().all())
    total_modules = len(all_modules)

    # Build previous summaries from earlier modules
    previous_summaries = []
    for m in all_modules:
        if m.order_index >= module.order_index:
            break
        if m.content_md:
            previous_summaries.append(
                {
                    "order_index": m.order_index,
                    "title": m.title,
                    "summary": m.content_md[:500],
                }
            )

    # --- Director for targeted editing ---
    director_brief = None
    if instructions and module.content_md:
        try:
            config = material.config or {}
            language = config.get("language", "Italian")
            edit_director_prompt = """You are the Director for a targeted module edit.
The user wants changes to an existing module. Read the current content and user instructions,
then produce a brief for the Writer telling it EXACTLY what to change.

Output ONLY valid JSON — no markdown fences, no commentary."""

            edit_user_prompt = f"""## Current Module Content (truncated)
{module.content_md[:4000]}

## User Instructions
{instructions}

## Your Task
Produce a JSON brief for the Writer:
{{
  "bloom_level": "apply",
  "teaching_brief": "Rewrite section X to focus on Y, keep section Z unchanged...",
  "key_concepts_order": ["entity1", "entity2"],
  "examples_to_use": ["new example based on user request"],
  "cross_module_links": "...",
  "exercises": ["updated exercise"],
  "common_mistakes": ["..."],
  "sections_to_keep": ["section heading to preserve as-is"],
  "sections_to_rewrite": ["section heading to change"]
}}

Write teaching_brief in {language}. Be specific about what to keep and what to change."""

            response = await _call_llm(
                system_prompt=edit_director_prompt,
                user_message=edit_user_prompt,
                temperature=0.2,
                max_tokens=2048,
            )

            text = response.strip()
            if text.startswith("```"):
                text = text.split("\n", 1)[1] if "\n" in text else text[3:]
                if text.endswith("```"):
                    text = text[:-3]
                text = text.strip()

            try:
                director_brief = json.loads(text)
            except json.JSONDecodeError:
                start = text.find("{")
                end = text.rfind("}") + 1
                if start >= 0 and end > start:
                    director_brief = json.loads(text[start:end])

        except Exception as exc:
            logger.warning("Edit Director failed (%s), regenerating fully", exc)

    # If no instructions, try to use the saved Director plan
    if not director_brief:
        gen_stats = material.generation_stats or {}
        saved_plan = gen_stats.get("director_plan", [])
        for b in saved_plan:
            if b.get("order_index") == module.order_index:
                director_brief = b
                break

    # Generate
    result_info = await _generate_module_content(
        db=db,
        redis_conn=redis_conn,
        material=material,
        module=module,
        module_spec=module_spec,
        document_ids=document_ids,
        previous_summaries=previous_summaries,
        total_modules=total_modules,
        director_brief=director_brief,
    )

    return {
        "module_id": str(module_id),
        "title": result_info["title"],
        "status": "regenerated",
    }


async def generate_block(
    block_type: str,
    instructions: str,
    section_context: str | None = None,
    document_summary: str | None = None,
    material_config: dict | None = None,
    kg_summary: str | None = None,
) -> dict:
    """Generate a single content block (paragraph, quiz, callout, etc.) for the editor.

    Lightweight synchronous LLM call — returns a dict matching DocumentBlock types.
    """
    config = material_config or {}
    tone = config.get("tone", "professionale")
    audience = config.get("audience", "professionisti")

    # Required fields per block type
    block_fields: dict[str, list[str]] = {
        "paragraph": ["type", "html", "outerTag"],
        "heading": ["type", "level", "text"],
        "callout": ["type", "html"],
        "columns": ["type", "columns", "content"],
        "quiz_mc": ["type", "question", "options", "explanation"],
        "quiz_mr": ["type", "question", "options", "explanation"],
        "quiz_tf": ["type", "statement", "correct", "explanation"],
        "quiz_open": ["type", "question", "rubric"],
        "quiz_match": ["type", "pairs"],
        "quiz_fill": ["type", "text", "gaps"],
        "image": ["type", "src", "caption", "alt"],
        "video": ["type", "url", "caption"],
    }

    fields = block_fields.get(block_type, ["type"])

    # Block-type-specific JSON examples
    examples: dict[str, str] = {
        "paragraph": '{"type":"paragraph","html":"<p>Content here...</p>","outerTag":"p"}',
        "heading": '{"type":"heading","level":2,"text":"Heading text"}',
        "callout": '{"type":"callout","html":"<p>Important note here...</p>"}',
        "columns": '{"type":"columns","columns":2,"content":["Left column...","Right column..."]}',
        "quiz_mc": '{"type":"quiz_mc","question":"...","options":[{"text":"...","correct":true},{"text":"...","correct":false}],"explanation":"..."}',
        "quiz_mr": '{"type":"quiz_mr","question":"...","options":[{"text":"...","correct":true},{"text":"...","correct":true},{"text":"...","correct":false}],"explanation":"..."}',
        "quiz_tf": '{"type":"quiz_tf","statement":"...","correct":true,"explanation":"..."}',
        "quiz_open": '{"type":"quiz_open","question":"...","rubric":"Evaluation criteria..."}',
        "quiz_match": '{"type":"quiz_match","pairs":[{"left":"...","right":"..."}]}',
        "quiz_fill": '{"type":"quiz_fill","text":"The ___ is important for ___","gaps":[{"position":0,"answer":"safety"},{"position":1,"answer":"compliance"}]}',
        "image": '{"type":"image","src":"","caption":"Description...","alt":"Alt text..."}',
        "video": '{"type":"video","url":"","caption":"Video description..."}',
    }

    example = examples.get(block_type, '{"type":"' + block_type + '"}')

    system_prompt = f"""Sei un instructional designer esperto. Genera un singolo blocco di contenuto per un modulo formativo.

REGOLE:
- Genera SOLO un oggetto JSON valido, nessun altro testo
- Il blocco deve essere di tipo "{block_type}"
- Il tono deve essere: {tone}
- Il pubblico target è: {audience}
- Il contenuto deve essere in italiano
- Per i quiz: crea domande stimolanti e pedagogicamente valide
- Per i paragrafi: scrivi HTML ben formattato con tag appropriati
- Per le colonne: crea contenuto bilanciato tra le colonne

Formato JSON richiesto (esempio):
{example}

Campi obbligatori: {", ".join(fields)}"""

    context_parts = []
    if section_context:
        context_parts.append(f"Contesto della sezione corrente:\n{section_context}")
    if document_summary:
        context_parts.append(f"Riassunto del modulo:\n{document_summary}")
    if kg_summary:
        context_parts.append(f"Concetti dal Knowledge Graph:\n{kg_summary}")
    context_block = "\n\n".join(context_parts) if context_parts else "Nessun contesto aggiuntivo."

    user_message = f"""Genera un blocco di tipo "{block_type}" seguendo queste istruzioni:

{instructions}

{context_block}

Rispondi SOLO con il JSON del blocco."""

    try:
        result = await _call_llm(
            system_prompt=system_prompt,
            user_message=user_message,
            temperature=0.5,
            max_tokens=2048,
        )

        # Strip markdown code fences
        cleaned = result.strip()
        if cleaned.startswith("```json"):
            cleaned = cleaned[len("```json") :].strip()
        elif cleaned.startswith("```"):
            cleaned = cleaned[3:].strip()
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3].strip()

        block = json.loads(cleaned)

        # Validate type field matches
        if block.get("type") != block_type:
            block["type"] = block_type

        return block

    except (json.JSONDecodeError, RuntimeError) as exc:
        logger.warning("generate_block failed (%s), returning placeholder", exc)
        # Fallback placeholder block
        fallback: dict = {"type": block_type}
        if block_type == "paragraph":
            fallback.update({"html": f"<p>{instructions}</p>", "outerTag": "p"})
        elif block_type == "heading":
            fallback.update({"level": 2, "text": instructions})
        elif block_type == "callout":
            fallback.update({"html": f"<p>{instructions}</p>"})
        elif block_type in ("quiz_mc", "quiz_mr"):
            fallback.update({"question": instructions, "options": [], "explanation": ""})
        elif block_type == "quiz_tf":
            fallback.update({"statement": instructions, "correct": True, "explanation": ""})
        elif block_type == "quiz_open":
            fallback.update({"question": instructions, "rubric": ""})
        elif block_type == "quiz_match":
            fallback.update({"pairs": []})
        elif block_type == "quiz_fill":
            fallback.update({"text": instructions, "gaps": []})
        elif block_type == "columns":
            fallback.update({"columns": 2, "content": [instructions, ""]})
        elif block_type == "image":
            fallback.update({"src": "", "caption": instructions, "alt": instructions})
        elif block_type == "video":
            fallback.update({"url": "", "caption": instructions})
        return fallback


async def regenerate_section(
    *,
    section_markdown: str,
    instructions: str,
    context_before: str | None = None,
    context_after: str | None = None,
    material_config: dict | None = None,
) -> str:
    """Regenerate a single section of a module based on user instructions.

    This is a lightweight, synchronous LLM call (no ARQ job) since a section
    is typically 200-800 words and the response takes 3-8 seconds.

    Args:
        section_markdown: The current markdown content of the section.
        instructions: User's editing instructions (e.g. "Rendi più conciso").
        context_before: Markdown of the section before (for narrative continuity).
        context_after: Markdown of the section after (for narrative continuity).
        material_config: Material configuration (tone, audience, etc.).

    Returns:
        The new section markdown.
    """
    config = material_config or {}
    tone = config.get("tone", "professionale")
    audience = config.get("audience", "professionisti")

    context_parts = []
    if context_before:
        context_parts.append(
            f"### Sezione precedente (per contesto, non modificarla):\n{context_before}"
        )
    if context_after:
        context_parts.append(
            f"### Sezione successiva (per contesto, non modificarla):\n{context_after}"
        )
    context_block = "\n\n".join(context_parts) if context_parts else "Nessun contesto aggiuntivo."

    system_prompt = f"""Sei un instructional designer esperto. Ti viene data una sezione di un modulo formativo e delle istruzioni per modificarla.

REGOLE:
- Riscrivi SOLO la sezione indicata, seguendo le istruzioni dell'utente
- Mantieni la stessa struttura markdown (## heading, paragrafi, > callout, liste)
- Mantieni lo stesso livello di heading (## se era ##, ### se era ###)
- Il tono deve essere: {tone}
- Il pubblico target è: {audience}
- Rispondi SOLO con il nuovo markdown della sezione, nessun altro testo
- Preserva la coerenza narrativa con le sezioni adiacenti"""

    user_message = f"""## Sezione da modificare:
{section_markdown}

## Istruzioni dell'utente:
{instructions}

## Contesto (sezioni adiacenti):
{context_block}

Riscrivi la sezione seguendo le istruzioni. Rispondi SOLO con il nuovo markdown."""

    result = await _call_llm(
        system_prompt=system_prompt,
        user_message=user_message,
        temperature=0.4,
        max_tokens=4096,
    )

    # Strip any markdown code fences the LLM might wrap the response in
    cleaned = result.strip()
    if cleaned.startswith("```markdown"):
        cleaned = cleaned[len("```markdown") :].strip()
    elif cleaned.startswith("```"):
        cleaned = cleaned[3:].strip()
    if cleaned.endswith("```"):
        cleaned = cleaned[:-3].strip()

    return cleaned
