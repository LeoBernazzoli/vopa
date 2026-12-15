#!/usr/bin/env python3
"""Manual end-to-end run of the v14 pipeline on a PDF, via OpenRouter (LLM + embeddings).

Usage:
    PYTHONPATH=src python scripts/manual/run_textbook_pipeline.py \
        --pdf /path/to/textbook.pdf \
        --pages 52-107 \
        --output-dir reports
"""

import argparse
import concurrent.futures
import json
import logging
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import fitz  # pymupdf
import openai

# ── Load .env before any VOPA imports ──
from dotenv import load_dotenv

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.generation.pipeline import CourseGenerationPipeline
from vopa.v14.ingestion.claude_entity_extractor import ClaudeEntityExtractor
from vopa.v14.ingestion.claude_relation_extractor import ClaudeRelationExtractor
from vopa.v14.ingestion.entity_type_discoverer import EntityTypeDiscoverer
from vopa.v14.ingestion.entity_validator import EntityValidator
from vopa.v14.ingestion.kvoting_extractor import KVotingEntityExtractor
from vopa.v14.ingestion.openai_embedding_provider import OpenAIEmbeddingProvider
from vopa.v14.ingestion.pipeline import (
    IngestionPipeline,
    SimpleEntityExtractor,
    SimpleRelationExtractor,
)
from vopa.v14.llm.claude_provider import ClaudeLLMProvider
from vopa.v14.models.config import (
    Audience,
    CourseAssessment,
    CourseConfig,
    ModuleFormat,
    Scope,
    ScopeDocument,
    Structure,
    VoiceConfig,
)
from vopa.v14.models.enums import (
    AssessmentStyle,
    CheckFrequency,
    CourseDifficulty,
    DocumentPriority,
    InteractionLevel,
    Seniority,
    Tone,
    VoiceFlexibility,
)
from vopa.v14.models.voice import VoiceDeliveryConfig
from vopa.v14.rendering.voice_renderer import VoiceRenderer

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("textbook_run")

# ── OpenRouter models (from vopa/config.py) ──
MODEL_CHEAP = "z-ai/glm-4.7-flash"
MODEL_QUALITY = "deepseek/deepseek-v3.2"
EMBEDDING_MODEL = "openai/text-embedding-ada-002"


# ═══════════════════════════════════════════════════════════════════
# OpenRouter → Anthropic adapter
# ═══════════════════════════════════════════════════════════════════


@dataclass
class _TextBlock:
    text: str


@dataclass
class _AnthropicLikeResponse:
    content: list


class _OpenRouterMessages:
    """Translates Anthropic `client.messages.create()` to OpenAI chat completions via OpenRouter."""

    def __init__(self, openai_client: openai.OpenAI):
        self._client = openai_client

    def create(
        self, *, model: str, max_tokens: int, temperature: float, system: str, messages: list
    ) -> _AnthropicLikeResponse:
        oai_messages = [{"role": "system", "content": system}]
        for msg in messages:
            oai_messages.append({"role": msg["role"], "content": msg["content"]})

        for attempt in range(3):
            try:
                response = self._client.chat.completions.create(
                    model=model,
                    temperature=temperature,
                    messages=oai_messages,
                )
                text = response.choices[0].message.content or ""
                return _AnthropicLikeResponse(content=[_TextBlock(text=text)])
            except Exception as e:
                if attempt < 2:
                    wait = 2**attempt
                    logger.warning(
                        f"OpenRouter call failed (attempt {attempt + 1}/3): {e}, retrying in {wait}s..."
                    )
                    time.sleep(wait)
                else:
                    raise


class OpenRouterAdapter:
    """Drop-in replacement for `anthropic.Anthropic` that routes through OpenRouter."""

    def __init__(self, api_key: str, timeout: float = 60.0):
        self._openai = openai.OpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=api_key,
            timeout=timeout,
        )
        self.messages = _OpenRouterMessages(self._openai)


# ═══════════════════════════════════════════════════════════════════
# PDF extraction
# ═══════════════════════════════════════════════════════════════════


def extract_pdf_pages(pdf_path: str, start_page: int, end_page: int) -> list[dict]:
    """Extract text from PDF page range using pymupdf. Returns sections list."""
    doc = fitz.open(pdf_path)
    total_pages = len(doc)
    end_page = min(end_page, total_pages)

    sections = []
    for page_num in range(start_page - 1, end_page):
        page = doc[page_num]
        text = page.get_text()
        if text.strip():
            sections.append(
                {
                    "content": text.strip(),
                    "heading": f"Pagina {page_num + 1}",
                    "page": page_num + 1,
                    "level": 1,
                }
            )
    doc.close()

    logger.info(
        f"Extracted {len(sections)} pages from {pdf_path} (pages {start_page}-{end_page} of {total_pages})"
    )
    return sections


# ═══════════════════════════════════════════════════════════════════
# Entity extractor factory (uses ClaudeEntityExtractor with discovered types)
# ═══════════════════════════════════════════════════════════════════


# ═══════════════════════════════════════════════════════════════════
# Pipeline construction (manual — to inject OpenRouter models)
# ═══════════════════════════════════════════════════════════════════


def create_ingestion(
    ckb: CompanyKnowledgeBase,
    or_adapter: OpenRouterAdapter,
    or_key: str,
    k_voting: int = 3,
    extraction_model: str = MODEL_QUALITY,
    embedding_model: str = EMBEDDING_MODEL,
    parser=None,
    llm=None,
) -> IngestionPipeline:
    """Build ingestion pipeline — all calls through OpenRouter.

    Uses ClaudeEntityExtractor with discovered entity types (from CKB).
    Includes EntityValidator for post-extraction quality filtering.
    """
    base_extractor = ClaudeEntityExtractor(
        client=or_adapter,
        model=extraction_model,
        fallback_extractor=SimpleEntityExtractor(),
    )
    # Apply discovered entity types if available
    if ckb.entity_type_definitions:
        base_extractor.set_entity_types(ckb.entity_type_definitions)

    if k_voting > 1:
        entity_extractor = KVotingEntityExtractor(base_extractor=base_extractor, k=k_voting)
    else:
        entity_extractor = base_extractor

    relation_extractor = ClaudeRelationExtractor(
        client=or_adapter,
        model=extraction_model,
        fallback_extractor=SimpleRelationExtractor(),
    )
    # Embeddings via OpenRouter (OpenAI-compatible API)
    embedding_client = openai.OpenAI(
        base_url="https://openrouter.ai/api/v1",
        api_key=or_key,
        timeout=60.0,
    )
    embedding_provider = OpenAIEmbeddingProvider(client=embedding_client, model=embedding_model)
    entity_validator = EntityValidator()

    return IngestionPipeline(
        ckb=ckb,
        parser=parser,
        entity_extractor=entity_extractor,
        relation_extractor=relation_extractor,
        embedding_provider=embedding_provider,
        entity_validator=entity_validator,
        normalize_entities=True,
        llm=llm,
    )


def create_generation(
    ckb: CompanyKnowledgeBase,
    or_adapter: OpenRouterAdapter,
    generation_model: str = MODEL_QUALITY,
) -> CourseGenerationPipeline:
    """Build generation pipeline with OpenRouter LLM."""
    llm = ClaudeLLMProvider(client=or_adapter, model=generation_model)
    return CourseGenerationPipeline(ckb=ckb, llm=llm)


# ═══════════════════════════════════════════════════════════════════
# Report generation
# ═══════════════════════════════════════════════════════════════════


def ingestion_report(ckb: CompanyKnowledgeBase, elapsed: float) -> str:
    """Build markdown ingestion report."""
    stats = ckb.stats()
    lines = [
        "## Ingestion Report",
        "",
        f"- **Processing time**: {elapsed:.1f}s",
        f"- **Documents**: {stats['documents']}",
        f"- **Entities**: {stats['entities']}",
        f"- **Relations**: {stats['relations']}",
        f"- **Chunks**: {stats['chunks']}",
        "",
    ]

    # Entity table
    if ckb.entities:
        lines.append("### Entities")
        lines.append("")
        lines.append("| # | Name | Type | Definition |")
        lines.append("|---|------|------|------------|")
        for i, entity in enumerate(ckb.entities.values(), 1):
            etype = (
                entity.entity_type.value
                if hasattr(entity.entity_type, "value")
                else str(entity.entity_type)
            )
            defn = (entity.definition or "")[:80].replace("|", "\\|")
            lines.append(f"| {i} | {entity.canonical_name} | {etype} | {defn} |")
        lines.append("")

    # Relation table
    if ckb.relations:
        lines.append("### Relations")
        lines.append("")
        lines.append("| Source → Target | Type |")
        lines.append("|-----------------|------|")
        for rel in ckb.relations.values():
            src = ckb.get_entity(rel.source_entity_id)
            tgt = ckb.get_entity(rel.target_entity_id)
            src_name = src.canonical_name if src else rel.source_entity_id[:8]
            tgt_name = tgt.canonical_name if tgt else rel.target_entity_id[:8]
            lines.append(
                f"| {src_name} → {tgt_name} | {rel.relation_type.value if hasattr(rel.relation_type, 'value') else rel.relation_type} |"
            )
        lines.append("")

    # Chunk stats
    if ckb.chunks:
        sizes = [len(c.content) for c in ckb.chunks.values()]
        avg_size = sum(sizes) / len(sizes) if sizes else 0
        lines.append(f"### Chunks: {len(sizes)} total, avg {avg_size:.0f} chars")
        lines.append("")

    return "\n".join(lines)


def generation_report(package, blueprint, elapsed: float) -> str:
    """Build markdown generation report."""
    lines = [
        "## Generation Report",
        "",
        f"- **Processing time**: {elapsed:.1f}s",
        f"- **Modules**: {len(package.modules)}",
        f"- **Estimated duration**: {blueprint.estimated_duration_minutes} min",
        "",
    ]

    # Blueprint modules
    lines.append("### Blueprint")
    lines.append("")
    for i, mod_bp in enumerate(blueprint.modules, 1):
        lines.append(
            f"{i}. **{mod_bp.title}** — {len(mod_bp.entity_ids)} entities, "
            f"~{mod_bp.estimated_duration_minutes} min"
        )
    lines.append("")

    # Bloom distribution summary
    from collections import Counter

    lines.append("### Bloom Distribution")
    lines.append("")
    lines.append("| Module | Beat Bloom Pattern | Distinct Levels |")
    lines.append("|--------|--------------------|-----------------|")
    all_patterns = []
    for i, mod in enumerate(package.modules, 1):
        bloom_counts = Counter(
            b.bloom_level.value if hasattr(b.bloom_level, "value") else str(b.bloom_level)
            for b in mod.skeleton.beats
        )
        pattern_str = ", ".join(f"{k}:{v}" for k, v in sorted(bloom_counts.items()))
        lines.append(f"| {i} | {pattern_str} | {len(bloom_counts)} |")
        all_patterns.append(frozenset(bloom_counts.items()))
    lines.append("")
    lines.append(
        f"**Distinct patterns across modules**: {len(set(all_patterns))}/{len(all_patterns)}"
    )
    lines.append("")

    # Per-module beats
    lines.append("### Module Details")
    lines.append("")
    for i, mod in enumerate(package.modules, 1):
        beat_types = [
            b.type.value if hasattr(b.type, "value") else str(b.type) for b in mod.skeleton.beats
        ]
        lines.append(f"#### Module {i}: {mod.title}")
        lines.append(f"- Beats: {' → '.join(beat_types)}")
        lines.append(f"- Duration: ~{mod.estimated_duration_minutes} min")

        # Sample TEACH content
        teach_beats = [
            b
            for b in mod.skeleton.beats
            if (b.type.value if hasattr(b.type, "value") else str(b.type)) == "teach"
        ]
        if teach_beats:
            topic = teach_beats[0].topic or "(no topic)"
            points = (
                [cp.point for cp in teach_beats[0].content_points[:2]]
                if teach_beats[0].content_points
                else []
            )
            lines.append(f"- Teach topic: _{topic}_")
            for p in points:
                lines.append(f"  - {p[:120]}")

        # Assessment
        if mod.assessment and mod.assessment.questions:
            lines.append(f"- Questions: {len(mod.assessment.questions)}")
            for q in mod.assessment.questions[:2]:
                bloom = (
                    q.bloom_level.value if hasattr(q.bloom_level, "value") else str(q.bloom_level)
                )
                lines.append(f"  - [{bloom}] {q.question_text[:100]}")
        lines.append("")

    # Assessment bloom distribution
    from collections import Counter as _Counter

    lines.append("### Assessment Bloom Distribution")
    lines.append("")
    lines.append("| Module | Questions | Bloom Levels | Distinct |")
    lines.append("|--------|-----------|--------------|----------|")
    all_q_blooms = []
    for i, mod in enumerate(package.modules, 1):
        if mod.assessment and mod.assessment.questions:
            q_blooms = [
                q.bloom_level.value if hasattr(q.bloom_level, "value") else str(q.bloom_level)
                for q in mod.assessment.questions
            ]
            bloom_dist = _Counter(q_blooms)
            dist_str = ", ".join(f"{k}:{v}" for k, v in sorted(bloom_dist.items()))
            lines.append(f"| {i} | {len(q_blooms)} | {dist_str} | {len(bloom_dist)} |")
            all_q_blooms.extend(q_blooms)
        else:
            lines.append(f"| {i} | 0 | — | — |")
    lines.append("")
    total_q = len(all_q_blooms)
    distinct_q_blooms = len(set(all_q_blooms))
    lines.append(f"**Total questions**: {total_q}, **Distinct bloom levels**: {distinct_q_blooms}")
    lines.append("")

    # Course opening
    if package.course_opening and package.course_opening.hook_content:
        lines.append("### Course Opening")
        lines.append(f"> {package.course_opening.hook_content[:300]}")
        lines.append("")

    return "\n".join(lines)


def quality_checks_report(ckb: CompanyKnowledgeBase, package, entity_type_defs) -> str:
    """V16.4 quality diagnostics — verify fixes are working."""
    from vopa.v14.ingestion.entity_validator import EntityValidator

    lines = [
        "## V16.4 Quality Checks",
        "",
    ]

    # ── Check 1: Ghost entities in final CKB ──
    ghost_patterns = EntityValidator.GHOST_PATTERNS
    ghost_entities = []
    for entity in ckb.entities.values():
        defn_lower = (entity.definition or "").lower()
        for pattern in ghost_patterns:
            if pattern in defn_lower:
                ghost_entities.append((entity.canonical_name, pattern))
                break

    status = "PASS" if len(ghost_entities) == 0 else "FAIL"
    lines.append(f"### Ghost Entities: {status}")
    lines.append(f"Found {len(ghost_entities)} ghost entities in final CKB.")
    if ghost_entities:
        for name, pattern in ghost_entities:
            lines.append(f"  - **{name}** (matched: `{pattern}`)")
    lines.append("")

    # ── Check 2: "Nel testo" prefixes ──
    nel_testo_entities = []
    prefixes = ["nel testo", "il testo descrive", "il testo menziona", "il materiale"]
    for entity in ckb.entities.values():
        defn_lower = (entity.definition or "").lower().strip()
        for prefix in prefixes:
            if defn_lower.startswith(prefix):
                nel_testo_entities.append((entity.canonical_name, entity.definition[:80]))
                break

    status = "PASS" if len(nel_testo_entities) == 0 else "FAIL"
    lines.append(f"### Paraphrase Prefixes: {status}")
    lines.append(
        f"Found {len(nel_testo_entities)} definitions starting with 'Nel testo' or similar."
    )
    if nel_testo_entities:
        for name, defn in nel_testo_entities:
            lines.append(f"  - **{name}**: _{defn}_")
    lines.append("")

    # ── Check 3: Raw text artifacts in TEACH beats ──
    raw_text_beats = []
    for mod in package.modules:
        for beat in mod.skeleton.beats:
            beat_type = beat.type.value if hasattr(beat.type, "value") else str(beat.type)
            if beat_type != "teach":
                continue
            for cp in beat.content_points:
                text = cp.point
                # Check for typographic spaces
                if any(c in text for c in "\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a"):
                    raw_text_beats.append((mod.title, "typographic_space", text[:80]))
                # Check for excessive newlines (>5 in 200 chars)
                if text[:200].count("\n") > 5:
                    raw_text_beats.append((mod.title, "excessive_newlines", text[:80]))

    status = "PASS" if len(raw_text_beats) == 0 else "FAIL"
    lines.append(f"### Raw Text Artifacts: {status}")
    lines.append(f"Found {len(raw_text_beats)} TEACH beats with raw text artifacts.")
    if raw_text_beats:
        for mod_title, issue, text in raw_text_beats[:5]:
            lines.append(f"  - **{mod_title}** [{issue}]: _{text}_")
    lines.append("")

    # ── Check 4: Entity type bloom diversity ──
    type_blooms = {d.bloom_default for d in entity_type_defs}
    status = "PASS" if len(type_blooms) >= 3 else "FAIL"
    lines.append(f"### Entity Type Bloom Diversity: {status}")
    lines.append(
        f"Distinct bloom_default values: {len(type_blooms)} ({', '.join(sorted(type_blooms))})"
    )
    lines.append("")

    # ── Check 5: Assessment bloom diversity ──
    all_q_blooms = set()
    total_questions = 0
    for mod in package.modules:
        if mod.assessment and mod.assessment.questions:
            for q in mod.assessment.questions:
                bloom = (
                    q.bloom_level.value if hasattr(q.bloom_level, "value") else str(q.bloom_level)
                )
                all_q_blooms.add(bloom)
                total_questions += 1
    status = "PASS" if len(all_q_blooms) >= 2 else "FAIL"
    lines.append(f"### Assessment Bloom Diversity: {status}")
    lines.append(
        f"{total_questions} questions across {len(all_q_blooms)} distinct bloom levels ({', '.join(sorted(all_q_blooms))})"
    )
    lines.append("")

    # ── Check 6: Beat bloom pattern diversity ──
    from collections import Counter

    beat_patterns = []
    for mod in package.modules:
        bloom_counts = Counter(
            b.bloom_level.value if hasattr(b.bloom_level, "value") else str(b.bloom_level)
            for b in mod.skeleton.beats
        )
        beat_patterns.append(frozenset(bloom_counts.items()))
    distinct_patterns = len(set(beat_patterns))
    status = (
        "PASS"
        if distinct_patterns >= 3 or distinct_patterns >= len(beat_patterns) * 0.6
        else "WARN"
    )
    lines.append(f"### Beat Bloom Pattern Diversity: {status}")
    lines.append(
        f"{distinct_patterns}/{len(beat_patterns)} distinct beat bloom patterns across modules"
    )
    lines.append("")

    # ── Summary ──
    checks = [
        ("Ghost entities", len(ghost_entities) == 0),
        ("Paraphrase prefixes", len(nel_testo_entities) == 0),
        ("Raw text artifacts", len(raw_text_beats) == 0),
        ("Entity type bloom diversity", len(type_blooms) >= 3),
        ("Assessment bloom diversity", len(all_q_blooms) >= 2),
        (
            "Beat bloom pattern diversity",
            distinct_patterns >= 3 or distinct_patterns >= len(beat_patterns) * 0.6,
        ),
    ]
    passed = sum(1 for _, ok in checks if ok)
    lines.append(f"### Summary: {passed}/{len(checks)} checks passed")
    lines.append("")
    for name, ok in checks:
        icon = "PASS" if ok else "FAIL"
        lines.append(f"- [{icon}] {name}")
    lines.append("")

    return "\n".join(lines)


# ═══════════════════════════════════════════════════════════════════
# Auto-numbering
# ═══════════════════════════════════════════════════════════════════


def next_report_number(output_dir: Path) -> int:
    """Find next N for textbook_{N}_report.md."""
    existing = sorted(output_dir.glob("textbook_*_report.md"))
    if not existing:
        return 1
    # Parse the highest number
    nums = []
    for p in existing:
        try:
            n = int(p.stem.split("_")[1])
            nums.append(n)
        except (IndexError, ValueError):
            pass
    return max(nums, default=0) + 1


# ═══════════════════════════════════════════════════════════════════
# Parallel ingestion (bypasses sequential _stage_extract_entities)
# ═══════════════════════════════════════════════════════════════════


def _extract_one_section(extractor, section: dict, document_id: str) -> list[dict]:
    """Extract entities from a single section (thread-safe).

    Applies zone filtering: skips sections with non-main_content zones
    (mirrors _stage_extract_entities zone logic for parallel extraction).
    """
    content = section.get("content", "")
    heading = section.get("heading", "")
    if not content.strip():
        return []
    # Zone filtering — skip non-content zones (footnotes, captions, tables, etc.)
    zone = section.get("_zone")
    if zone and zone not in ("main_content",):
        return []
    extracted = extractor.extract_entities(text=content, section=heading, document_id=document_id)
    for e in extracted:
        e["_section"] = heading
        e["_page"] = section.get("page")
        e["_raw_text"] = content[:500]
    return extracted


def _extract_relations_for_chunk(relation_extractor, chunk, entity_by_id, document_id):
    """Extract relations from a single chunk (thread-safe LLM call)."""
    chunk_entity_ids = set(chunk.entity_ids)
    chunk_entities = [entity_by_id[eid] for eid in chunk_entity_ids if eid in entity_by_id]
    if len(chunk_entities) < 2:
        return []
    try:
        return relation_extractor.extract_relations(
            entities=chunk_entities,
            text=chunk.content,
            document_id=document_id,
        )
    except Exception as e:
        logger.warning(f"Relation extraction failed for chunk {chunk.id[:8]}: {e}")
        return []


def parallel_ingest(
    pipeline: IngestionPipeline,
    ckb: CompanyKnowledgeBase,
    raw_text: str,
    title: str,
    language: str,
    sections: list[dict],
    max_workers: int = 20,
    config=None,
):
    """Run ingestion with parallel entity extraction.

    Replaces pipeline.ingest_text() — does Stage 2 (entity extraction) in
    parallel with ThreadPoolExecutor, then feeds back into the pipeline for
    stages 3-6 (reconcile, normalize, chunk, relations, hierarchy).
    """
    import hashlib

    from vopa.v14.models.enums import DocumentStatus

    # Register document (same as pipeline.ingest_text)
    content_hash = hashlib.sha256(raw_text.encode()).hexdigest()
    doc = ckb.register_document(
        filename=f"{title}.txt",
        title=title,
        uploaded_by="",
        language=language,
        content_hash=content_hash,
        format_str="txt",
    )
    ckb.update_document_status(doc.id, DocumentStatus.PROCESSING)

    parsed = {
        "title": title,
        "sections": sections,
        "raw_text": raw_text,
        "page_count": len(sections),
    }

    # ── Stage 2: Parallel entity extraction ──
    all_entities = []
    completed = 0
    total = len([s for s in sections if s.get("content", "").strip()])
    logger.info(f"Extracting entities from {total} sections with {max_workers} workers...")

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {
            pool.submit(_extract_one_section, pipeline.entity_extractor, section, doc.id): section
            for section in sections
            if section.get("content", "").strip()
        }
        for future in concurrent.futures.as_completed(futures):
            section = futures[future]
            try:
                entities = future.result()
                all_entities.extend(entities)
                completed += 1
                if completed % 10 == 0 or completed == total:
                    logger.info(
                        f"  Entity extraction: {completed}/{total} sections done ({len(all_entities)} entities so far)"
                    )
            except Exception as e:
                completed += 1
                logger.warning(f"  Entity extraction failed for {section.get('heading', '?')}: {e}")

    logger.info(f"Extracted {len(all_entities)} raw entities from {total} sections")

    # ── Stages 3-6: Reconcile, validate, chunk, relations, co-occurrence, hierarchy ──
    logger.info("Stage 3: Reconciling entities...")
    reconciled = pipeline._stage_reconcile(all_entities, doc)
    logger.info(f"Stage 3 done: {len(reconciled)} reconciled entities")

    logger.info("Stage 3.5: Validating entities...")
    reconciled = pipeline._stage_validate_entities(reconciled)
    logger.info(f"Stage 3.5 done: {len(reconciled)} validated entities")

    # ── Stage 3.6: Normalize & Valorize (LLM schema selection + definition consolidation) ──
    if pipeline.normalize_entities:
        logger.info("Stage 3.6: Normalize & Valorize...")
        pre_normalize_count = len(reconciled)
        # Clear CKB entities — normalize re-reconciles from scratch
        ckb.entities.clear()
        ckb._name_index.clear()
        ckb._alias_index.clear()
        all_entities, reconciled = pipeline._stage_normalize_and_valorize(
            all_entities, parsed, doc, config=config
        )
        logger.info(
            f"Stage 3.6 done: {pre_normalize_count} → {len(reconciled)} entities (normalized)"
        )

    # Chunk & index — disable sequential embedding, do parallel after
    logger.info("Stage 4: Chunking and indexing...")
    embedding_provider = pipeline.embedding_provider
    pipeline.embedding_provider = None  # prevent sequential embedding in _create_chunk
    chunks = pipeline._stage_chunk_and_index(parsed, reconciled, doc)
    pipeline.embedding_provider = embedding_provider  # restore
    logger.info(f"Stage 4 done: {len(chunks)} chunks created")

    # Parallel embeddings — all at once
    if embedding_provider and chunks:
        logger.info(
            f"Stage 4b: Parallel embedding {len(chunks)} chunks with {max_workers} workers..."
        )

        def _embed_chunk(chunk):
            try:
                chunk.embedding = embedding_provider.embed(chunk.content[:2000])
            except Exception as e:
                logger.warning(f"Embedding failed for chunk {chunk.id[:8]}: {e}")
            return chunk

        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
            list(pool.map(_embed_chunk, chunks))
        logger.info(f"Stage 4b done: embeddings for {len(chunks)} chunks")

    logger.info("Stage 5: Extracting relations (per-chunk, parallel)...")
    entity_by_id = {e.id: e for e in reconciled}
    qualifying_chunks = [
        c for c in chunks if len(set(c.entity_ids) & set(entity_by_id.keys())) >= 2
    ]
    logger.info(f"  {len(qualifying_chunks)} chunks qualify for relation extraction (>=2 entities)")

    all_raw_relations = []
    done_rel = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {
            pool.submit(
                _extract_relations_for_chunk,
                pipeline.relation_extractor,
                chunk,
                entity_by_id,
                doc.id,
            ): chunk
            for chunk in qualifying_chunks
        }
        for future in concurrent.futures.as_completed(futures):
            try:
                rels = future.result()
                all_raw_relations.extend(rels)
                done_rel += 1
                if done_rel % 20 == 0 or done_rel == len(qualifying_chunks):
                    logger.info(
                        f"  Relation extraction: {done_rel}/{len(qualifying_chunks)} chunks done ({len(all_raw_relations)} raw relations)"
                    )
            except Exception as e:
                done_rel += 1
                logger.warning(f"  Relation extraction chunk failed: {e}")

    # Deduplicate and persist (sequential — modifies CKB)
    from vopa.v14.models.ckb import Relation
    from vopa.v14.models.enums import PrerequisiteStrength, RelationType

    seen_pairs = set()
    new_relations = 0
    for raw in all_raw_relations:
        source_entity = ckb.find_entity_by_name(raw["source_name"])
        target_entity = ckb.find_entity_by_name(raw["target_name"])
        if not source_entity or not target_entity:
            continue
        rel_type = RelationType(raw["relation_type"])
        pair_key = (source_entity.id, target_entity.id, rel_type.value)
        if pair_key in seen_pairs:
            continue
        seen_pairs.add(pair_key)
        existing = ckb.find_relation(source_entity.id, target_entity.id, rel_type)
        if existing:
            if raw["confidence"] > existing.confidence:
                existing.confidence = raw["confidence"]
            continue
        prereq_strength = None
        if raw.get("prerequisite_strength"):
            prereq_strength = PrerequisiteStrength(raw["prerequisite_strength"])
        relation = Relation(
            source_entity_id=source_entity.id,
            target_entity_id=target_entity.id,
            relation_type=rel_type,
            confidence=raw["confidence"],
            evidence_text=raw.get("evidence_text", ""),
            evidence_document_id=doc.id,
            prerequisite_strength=prereq_strength,
        )
        ckb.add_relation(relation)
        new_relations += 1
    logger.info(f"Stage 5 done: {new_relations} relations extracted (parallel)")

    logger.info("Stage 5.5: Co-occurrence relations...")
    pipeline._stage_cooccurrence_relations(chunks, doc)
    logger.info("Stage 5.5 done: co-occurrence relations created")

    logger.info("Stage 5.6: Pruning relations...")
    pipeline._prune_relations()
    logger.info(f"Stage 5.6 done: {len(ckb.relations)} relations after pruning")

    logger.info("Stage 6: Updating hierarchy...")
    pipeline._stage_update_hierarchy()
    logger.info("Stage 6 done: hierarchy updated")

    # Update document metadata
    doc.extracted_entities_count = len(reconciled)
    doc.parsed_sections_count = len(sections)
    ckb.update_document_status(doc.id, DocumentStatus.INDEXED)

    return doc


# ═══════════════════════════════════════════════════════════════════
# Parallel generation — ALL calls at once (no rate limits)
# ═══════════════════════════════════════════════════════════════════


def _generate_one_question(assess_gen, obj, ckb, config):
    """Generate question + wrong answers for ONE objective (thread-safe)."""
    from vopa.v14.models.runtime import AssessmentQuestion

    entity = None
    if obj.source_entity_ids:
        entity = ckb.get_entity(obj.source_entity_ids[0])

    chunks = []
    if obj.source_chunk_ids:
        for cid in obj.source_chunk_ids[:1]:
            chunk = ckb.get_chunk(cid)
            if chunk:
                chunks.append(chunk)

    question_text = assess_gen._bloom_question(obj, entity, chunks, config)
    wrong_answers = assess_gen._generate_wrong_answers(obj, entity, question_text, config)

    # Use AssessmentGenerator methods for key_points and variations (V16.5 fixes 2+3)
    key_points = assess_gen._generate_key_points(entity, question_text, obj.bloom_level, config)
    variations = assess_gen._cap_variations(entity.aliases if entity else [])

    return AssessmentQuestion(
        bloom_level=obj.bloom_level,
        objective_id=obj.id,
        question_text=question_text,
        evaluation={
            "correct_answer_key_points": key_points,
            "acceptable_variations": variations,
            "common_wrong_answers": [
                {
                    "pattern": wa.pattern,
                    "misconception_type": wa.misconception_type.value,
                    "correction_hint": wa.correction_hint,
                }
                for wa in wrong_answers
            ],
        },
        source_chunk_id=chunks[0].id if chunks else "",
        source_citation=chunks[0].content[:200] if chunks else "",
    )


def parallel_generate_package(gen_pipeline, config, blueprint, max_workers=1000):
    """Fire ALL generation calls at once — skeleton + assessment per-objective.

    No rate limits on OpenRouter, so we run everything concurrently:
    - 5 skeleton generators (1 per module)
    - ~350 question generators (1 per objective across all modules)
    - ~5 conversational criteria (1 per module)
    All in one giant thread pool.
    """
    from vopa.v14.models.enums import AssessmentStyle
    from vopa.v14.models.runtime import ModuleAssessment

    total = len(blueprint.modules)
    total_objectives = sum(len(bp.objectives) for bp in blueprint.modules)
    logger.info(
        f"Parallel generation: {total} modules, {total_objectives} objectives, {max_workers} workers"
    )

    assess_gen = gen_pipeline.assessment_generator
    skel_gen = gen_pipeline.skeleton_generator
    ckb = gen_pipeline.ckb
    style = config.assessment.assessment_style
    passing_score = config.assessment.passing_score

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        # ── Phase 4: Skeleton — all modules at once ──
        skel_futures = {}
        for i, bp in enumerate(blueprint.modules):
            topic_groups = getattr(bp, "topic_groups", None)
            fut = pool.submit(skel_gen.generate_module, bp, config, i, total, topic_groups)
            skel_futures[fut] = i

        # ── Phase 5a: Questions — all objectives at once ──
        # Key: (module_idx, obj_idx) → future
        question_futures = {}
        for mod_i, bp in enumerate(blueprint.modules):
            if style in (AssessmentStyle.QUIZ, AssessmentStyle.MIXED):
                for obj_j, obj in enumerate(bp.objectives):
                    fut = pool.submit(_generate_one_question, assess_gen, obj, ckb, config)
                    question_futures[fut] = (mod_i, obj_j)

        # ── Phase 5b: Conversational criteria — all modules at once ──
        criteria_futures = {}
        for mod_i, bp in enumerate(blueprint.modules):
            if style in (AssessmentStyle.CONVERSATIONAL, AssessmentStyle.MIXED):
                fut = pool.submit(assess_gen._generate_conversational_criteria, bp, config)
                criteria_futures[fut] = mod_i

        # ── Collect skeleton results ──
        modules = [None] * total
        for future in concurrent.futures.as_completed(skel_futures):
            idx = skel_futures[future]
            try:
                module = future.result()
                modules[idx] = module
                logger.info(f"  Skeleton {idx + 1}/{total} done: {module.title}")
            except Exception as e:
                logger.error(f"  Skeleton {idx + 1}/{total} failed: {e}")
                raise

        # ── Collect question results ──
        # questions[mod_i] = {obj_j: AssessmentQuestion}
        questions_by_module = {i: {} for i in range(total)}
        done_q = 0
        for future in concurrent.futures.as_completed(question_futures):
            mod_i, obj_j = question_futures[future]
            try:
                q = future.result()
                questions_by_module[mod_i][obj_j] = q
                done_q += 1
                if done_q % 50 == 0 or done_q == len(question_futures):
                    logger.info(f"  Questions: {done_q}/{len(question_futures)} done")
            except Exception as e:
                logger.warning(f"  Question (mod={mod_i}, obj={obj_j}) failed: {e}")

        # ── Collect criteria results ──
        criteria_by_module = {}
        for future in concurrent.futures.as_completed(criteria_futures):
            mod_i = criteria_futures[future]
            try:
                criteria_by_module[mod_i] = future.result()
            except Exception as e:
                logger.warning(f"  Criteria mod={mod_i} failed: {e}")

    # ── Assemble assessments onto modules ──
    for mod_i in range(total):
        bp = blueprint.modules[mod_i]
        qs = questions_by_module.get(mod_i, {})
        ordered_questions = [qs[j] for j in sorted(qs.keys())]

        modules[mod_i].assessment = ModuleAssessment(
            type=style,
            passing_score=passing_score,
            questions=ordered_questions if ordered_questions else None,
            conversational_criteria=criteria_by_module.get(mod_i),
        )

    # ── Phase 6: Package Assembly ──
    logger.info("Phase 6: Package Assembly")
    package = gen_pipeline.package_assembler.assemble(modules, blueprint, config)
    logger.info(f"Package generated: {len(package.modules)} modules")
    return package


# ═══════════════════════════════════════════════════════════════════
# Main
# ═══════════════════════════════════════════════════════════════════


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description="Run full V14 pipeline on a PDF textbook")
    parser.add_argument("--pdf", required=True, help="Path to the PDF file")
    parser.add_argument("--pages", default="52-107", help="Page range, e.g. 52-107")
    parser.add_argument("--output-dir", default="reports", help="Output directory")
    parser.add_argument(
        "--title", default=None, help="Course title (auto-detected from filename if omitted)"
    )
    parser.add_argument("--max-modules", type=int, default=5, help="Max modules to generate")
    parser.add_argument(
        "--k-voting",
        type=int,
        default=3,
        help="K-voting rounds (1=single pass, >1=consensus voting)",
    )
    parser.add_argument(
        "--extraction-model",
        default=MODEL_QUALITY,
        help=f"OpenRouter model for extraction (default: {MODEL_QUALITY})",
    )
    parser.add_argument(
        "--generation-model",
        default=MODEL_QUALITY,
        help=f"OpenRouter model for generation (default: {MODEL_QUALITY})",
    )
    parser.add_argument(
        "--embedding-model",
        default=EMBEDDING_MODEL,
        help=f"Embedding model via OpenRouter (default: {EMBEDDING_MODEL})",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=100,
        help="Max parallel API calls for entity extraction (default: 100)",
    )
    parser.add_argument(
        "--output-format",
        default="full_course",
        choices=[
            "full_course",
            "exercises_only",
            "concept_map",
            "remedial",
            "deep_dive",
            "summary",
        ],
        help="Output format profile (default: full_course)",
    )
    parser.add_argument(
        "--parser",
        default="pymupdf",
        choices=["pymupdf", "adaptive", "mistral", "dotsocr"],
        help="Document parser (pymupdf=basic, adaptive=PyMuPDF+OCR fallback, mistral=Mistral OCR, dotsocr=VLM)",
    )
    parser.add_argument(
        "--admin-instructions",
        default="",
        help="Admin instructions injected into the generation prompt",
    )
    args = parser.parse_args()

    # Parse page range
    start_page, end_page = (int(x) for x in args.pages.split("-"))
    title = args.title or Path(args.pdf).stem.replace("_", " ")

    # Validate API key
    or_key = os.getenv("OPENROUTER_API_KEY")
    if not or_key:
        sys.exit("ERROR: OPENROUTER_API_KEY not set in .env")

    extraction_model = args.extraction_model
    generation_model = args.generation_model
    embedding_model = args.embedding_model
    logger.info(f"Models — extraction: {extraction_model}, generation: {generation_model}")
    logger.info(f"Embeddings: {embedding_model} (via OpenRouter)")

    # Create client (all calls go through OpenRouter)
    or_adapter = OpenRouterAdapter(api_key=or_key)

    # ── 1. Extract PDF ──
    # Create parser first — determines how sections are extracted
    doc_parser = None
    if args.parser in ("adaptive", "mistral"):
        try:
            from vopa.v14.ingestion.adaptive_parser import AdaptiveParser

            ocr_backend = "mistral" if args.parser == "mistral" else "local"
            doc_parser = AdaptiveParser(ocr_backend=ocr_backend)
            logger.info(f"Using AdaptiveParser (ocr_backend={ocr_backend})")
        except ImportError as e:
            logger.warning(f"AdaptiveParser not available ({e}), falling back to pymupdf")
    elif args.parser == "dotsocr":
        try:
            from vopa.v14.ingestion.dotsocr_parser import DotsOCRParser

            doc_parser = DotsOCRParser(backend="replicate")
            logger.info("Using DotsOCRParser (replicate backend)")
        except ImportError as e:
            logger.warning(f"DotsOCRParser not available ({e}), falling back to pymupdf")

    if doc_parser:
        # Structured parser path: zone-aware sections with _zone metadata
        logger.info(f"Parsing PDF pages {start_page}-{end_page} with {args.parser}...")
        parsed = doc_parser.parse(args.pdf, page_range=(start_page, end_page))
        sections = parsed["sections"]
        raw_text = parsed["raw_text"]
    else:
        # PyMuPDF path: basic text extraction (no _zone metadata)
        logger.info(f"Extracting PDF pages {start_page}-{end_page} from {args.pdf}")
        sections = extract_pdf_pages(args.pdf, start_page, end_page)
        raw_text = "\n\n".join(s["content"] for s in sections)

    total_chars = sum(len(s["content"]) for s in sections)
    logger.info(f"Extracted {len(sections)} sections, {total_chars:,} characters")

    # ── 1b. Entity Type Discovery (Phase A1) ──
    logger.info("Phase A1: Discovering entity types from sample pages...")
    discoverer = EntityTypeDiscoverer(client=or_adapter, model=extraction_model)
    # Use only main_content sections for type discovery (skip footnotes, captions)
    discovery_sections = [
        s for s in sections[:10] if not s.get("_zone") or s.get("_zone") == "main_content"
    ]
    sample_text = "\n\n".join(s["content"] for s in discovery_sections)
    entity_type_defs = discoverer.discover(
        sample_text=sample_text,
        course_objective=title,
        audience_role="studente",
        audience_seniority="entry",
        focus_areas="tutti gli argomenti del testo",
        difficulty="base",
    )
    logger.info(
        f"Discovered {len(entity_type_defs)} entity types: {[d.name for d in entity_type_defs]}"
    )

    # ── 2. Build config (needed for normalize stage during ingestion) ──
    config = CourseConfig(
        title=title,
        language="it",
        audience=Audience(role="studente", seniority=Seniority.ENTRY),
        scope=Scope(source_documents=[]),  # updated after doc registration
        structure=Structure(
            target_duration_minutes=45,
            max_modules=args.max_modules,
            difficulty=CourseDifficulty.BASE,
            module_format=ModuleFormat(
                include_hook=True,
                include_practice=True,
                include_recap=True,
                check_frequency=CheckFrequency.PER_CONCEPT,
            ),
        ),
        voice=VoiceConfig(
            tone=Tone.PROFESSIONAL,
            interaction_level=InteractionLevel.HIGH,
            flexibility=VoiceFlexibility.BALANCED,
        ),
        assessment=CourseAssessment(
            assessment_style=AssessmentStyle.MIXED,
            passing_score=0.7,
        ),
        output_format=args.output_format,
        admin_instructions=args.admin_instructions,
    )

    # ── 3. Ingest (parallel entity extraction + normalize) ──
    logger.info(f"Starting ingestion pipeline (concurrency={args.concurrency})...")
    ckb = CompanyKnowledgeBase()
    ckb.set_entity_type_definitions(entity_type_defs)

    # Create LLM for normalizer (same model as extraction)
    ingestion_llm = ClaudeLLMProvider(client=or_adapter, model=extraction_model)
    ingestion = create_ingestion(
        ckb,
        or_adapter,
        or_key,
        k_voting=args.k_voting,
        extraction_model=extraction_model,
        embedding_model=embedding_model,
        parser=doc_parser,
        llm=ingestion_llm,
    )

    t0 = time.time()
    doc = parallel_ingest(
        pipeline=ingestion,
        ckb=ckb,
        raw_text=raw_text,
        title=title,
        language="it",
        sections=sections,
        max_workers=args.concurrency,
        config=config,
    )
    ingestion_elapsed = time.time() - t0

    # Update config scope with actual document ID
    config.scope.source_documents = [
        ScopeDocument(document_id=doc.id, priority=DocumentPriority.PRIMARY),
    ]

    stats = ckb.stats()
    logger.info(
        f"Ingestion complete: {stats['entities']} entities, "
        f"{stats['relations']} relations, {stats['chunks']} chunks "
        f"in {ingestion_elapsed:.1f}s"
    )

    # ── 4. Generate course ──
    logger.info("Starting generation pipeline...")

    generation = create_generation(ckb, or_adapter, generation_model=generation_model)

    t1 = time.time()
    blueprint = generation.generate_blueprint(config)
    logger.info(f"Blueprint: {len(blueprint.modules)} modules")

    from vopa.v14.models.enums import BlueprintStatus

    blueprint.status = BlueprintStatus.APPROVED
    package = parallel_generate_package(generation, config, blueprint, max_workers=1000)
    generation_elapsed = time.time() - t1

    logger.info(f"Generation complete: {len(package.modules)} modules in {generation_elapsed:.1f}s")

    # ── 4. Voice rendering ──
    logger.info("Starting voice rendering...")
    voice_llm = ClaudeLLMProvider(client=or_adapter, model=generation_model)
    voice_renderer = VoiceRenderer(ckb=ckb, llm=voice_llm)
    voice_config = VoiceDeliveryConfig(agent_name="Tutor", language="it")

    t2 = time.time()
    voice_package = voice_renderer.render(package, voice_config)
    voice_elapsed = time.time() - t2
    voice_beat_count = sum(len(vm.voice_beats) for vm in voice_package.modules)
    logger.info(
        f"Voice rendering complete: {len(voice_package.modules)} modules, "
        f"{voice_beat_count} beats in {voice_elapsed:.1f}s"
    )

    # ── 5. Export (V18: markdown, SCORM, slides) ──
    logger.info("Starting V18 exports...")
    export_results = {}
    export_dir = Path(args.output_dir) / "exports"
    export_dir.mkdir(parents=True, exist_ok=True)

    try:
        # Register exporters by importing their modules
        import vopa.v14.rendering.markdown_exporter  # noqa: F401
        import vopa.v14.rendering.scorm_exporter  # noqa: F401
        import vopa.v14.rendering.slide_exporter  # noqa: F401
        from vopa.v14.rendering.export_factory import get_exporter
        from vopa.v14.rendering.scorm_validator import SCORMValidator

        t3 = time.time()

        # Markdown export
        try:
            md_exporter = get_exporter("markdown")
            md_path = str(export_dir / "course.md")
            md_result = md_exporter.export(package, md_path, include_metadata=True)
            export_results["markdown"] = md_result
            logger.info(f"Markdown export: {md_result.file_size_bytes:,} bytes -> {md_path}")
        except Exception as e:
            logger.error(f"Markdown export failed: {e}")

        # SCORM export
        scorm_validation = None
        try:
            scorm_exporter = get_exporter("scorm")
            scorm_path = str(export_dir / "course_scorm.zip")
            scorm_result = scorm_exporter.export(package, scorm_path)
            export_results["scorm"] = scorm_result
            logger.info(f"SCORM export: {scorm_result.file_size_bytes:,} bytes -> {scorm_path}")

            # Validate SCORM package
            validator = SCORMValidator()
            scorm_validation = validator.validate(scorm_path)
            logger.info(
                f"SCORM validation: valid={scorm_validation.valid}, errors={len(scorm_validation.errors)}, warnings={len(scorm_validation.warnings)}"
            )
        except Exception as e:
            logger.error(f"SCORM export failed: {e}")

        # Slides export
        try:
            slide_exporter = get_exporter("slides")
            pptx_path = str(export_dir / "course_slides.pptx")
            slide_result = slide_exporter.export(package, pptx_path)
            export_results["slides"] = slide_result
            logger.info(f"Slides export: {slide_result.file_size_bytes:,} bytes -> {pptx_path}")
        except Exception as e:
            logger.error(f"Slides export failed: {e}")

        export_elapsed = time.time() - t3
        logger.info(
            f"All exports complete in {export_elapsed:.1f}s ({len(export_results)}/3 succeeded)"
        )

    except ImportError as e:
        logger.warning(f"Export modules not available ({e}), skipping V18 exports")
        export_elapsed = 0.0
        scorm_validation = None

    # ── 6. Save outputs ──
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    n = next_report_number(output_dir)

    # Save JSON package
    json_path = output_dir / f"textbook_{n}_package.json"
    package_dict = package.to_dict()
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(package_dict, f, indent=2, ensure_ascii=False)
    logger.info(f"Package JSON saved: {json_path}")

    # Save voice package JSON
    voice_json_path = output_dir / f"textbook_{n}_voice_package.json"
    voice_dict = voice_package.to_dict()
    with open(voice_json_path, "w", encoding="utf-8") as f:
        json.dump(voice_dict, f, indent=2, ensure_ascii=False)
    logger.info(f"Voice package JSON saved: {voice_json_path}")

    # Build and save markdown report
    report_lines = [
        f"# Textbook Run #{n}",
        "",
        f"- **PDF**: `{args.pdf}`",
        f"- **Pages**: {start_page}-{end_page} ({len(sections)} extracted)",
        f"- **Characters**: {total_chars:,}",
        f"- **Models**: extraction={extraction_model}, generation={generation_model}",
        f"- **Output format**: {args.output_format}",
        f"- **Admin instructions**: {args.admin_instructions or '(none)'}",
        f"- **Entity types discovered**: {len(entity_type_defs)}",
        f"- **K-voting**: {args.k_voting}",
        "",
        "### Entity Type Definitions (bloom diversity)",
        "",
        "| Entity Type | bloom_default | base_type |",
        "|-------------|---------------|-----------|",
        *[f"| {d.name} | {d.bloom_default} | {d.base_type} |" for d in entity_type_defs],
        "",
        f"- **Date**: {time.strftime('%Y-%m-%d %H:%M')}",
        "",
        ingestion_report(ckb, ingestion_elapsed),
        generation_report(package, blueprint, generation_elapsed),
        "",
        "## Voice Rendering Report",
        "",
        f"- **Processing time**: {voice_elapsed:.1f}s",
        f"- **Modules**: {len(voice_package.modules)}",
        f"- **Total beats**: {voice_beat_count}",
        f"- **System prompt length**: {len(voice_package.agent_system_prompt)} chars",
        "",
        quality_checks_report(ckb, package, entity_type_defs),
    ]

    # Export report (V18)
    if export_results:
        report_lines.extend(
            [
                "",
                "## V18 Export Report",
                "",
                f"- **Processing time**: {export_elapsed:.1f}s",
                f"- **Formats exported**: {len(export_results)}/3",
                "",
                "| Format | Size | Output |",
                "|--------|------|--------|",
            ]
        )
        for fmt, result in sorted(export_results.items()):
            size_kb = result.file_size_bytes / 1024
            report_lines.append(f"| {fmt} | {size_kb:.1f} KB | `{result.output_path}` |")

        if scorm_validation is not None:
            report_lines.extend(
                [
                    "",
                    f"- **SCORM validation**: {'PASS' if scorm_validation.valid else 'FAIL'}",
                    f"- **SCORM errors**: {len(scorm_validation.errors)}",
                    f"- **SCORM warnings**: {len(scorm_validation.warnings)}",
                ]
            )
            if scorm_validation.metadata:
                report_lines.append(f"- **SCORM metadata**: {scorm_validation.metadata}")
    report_md = "\n".join(report_lines)

    report_path = output_dir / f"textbook_{n}_report.md"
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(report_md)
    logger.info(f"Report saved: {report_path}")

    # Print report to stdout
    print("\n" + "=" * 60)
    print(report_md)
    print("=" * 60)
    output_lines = ["\nOutputs:", f"  {report_path}", f"  {json_path}", f"  {voice_json_path}"]
    if export_results:
        output_lines.append(f"  {export_dir}/ ({len(export_results)} exports)")
    print("\n".join(output_lines))


if __name__ == "__main__":
    main()
