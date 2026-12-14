#!/usr/bin/env python3
"""Manual skeleton-only run of the v14 pipeline on a PDF — max parallelism, no rate limits.

Usage:
    PYTHONPATH=src python scripts/manual/run_skeleton_pipeline.py \
        --pdf /path/to/textbook.pdf \
        --pages 20-120 \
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

import fitz
import openai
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
from vopa.v14.models.ckb import Relation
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
    PrerequisiteStrength,
    RelationType,
    Seniority,
    Tone,
    VoiceFlexibility,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("skeleton_run")

MODEL_EXTRACTION_DEFAULT = "deepseek/deepseek-v3.2"
MODEL_GENERATION_DEFAULT = "deepseek/deepseek-v3.2"
EMBEDDING_MODEL = "openai/text-embedding-ada-002"
MAX_WORKERS = 1000


# ═══════════════════════════════════════════════════════════════════
# OpenRouter adapter (same as run_textbook_pipeline.py)
# ═══════════════════════════════════════════════════════════════════


@dataclass
class _TextBlock:
    text: str


@dataclass
class _AnthropicLikeResponse:
    content: list


class _OpenRouterMessages:
    def __init__(self, openai_client):
        self._client = openai_client

    def create(self, *, model, max_tokens, temperature, system, messages):
        oai_messages = [{"role": "system", "content": system}]
        for msg in messages:
            oai_messages.append({"role": msg["role"], "content": msg["content"]})
        for attempt in range(3):
            try:
                response = self._client.chat.completions.create(
                    model=model,
                    max_completion_tokens=16384,
                    temperature=temperature,
                    messages=oai_messages,
                )
                text = response.choices[0].message.content or ""
                return _AnthropicLikeResponse(content=[_TextBlock(text=text)])
            except Exception:
                if attempt < 2:
                    time.sleep(2**attempt)
                else:
                    raise


class OpenRouterAdapter:
    def __init__(self, api_key, timeout=60.0):
        self._openai = openai.OpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=api_key,
            timeout=timeout,
            max_retries=1,
        )
        self.messages = _OpenRouterMessages(self._openai)


# ═══════════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════════


def extract_pdf_pages(pdf_path, start_page, end_page):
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
    return sections


def _extract_one_section(extractor, section, document_id):
    content = section.get("content", "")
    heading = section.get("heading", "")
    if not content.strip():
        return []
    extracted = extractor.extract_entities(text=content, section=heading, document_id=document_id)
    for e in extracted:
        e["_section"] = heading
        e["_page"] = section.get("page")
    return extracted


def _extract_relations_for_chunk(relation_extractor, chunk, entity_by_id, document_id):
    chunk_entities = [entity_by_id[eid] for eid in set(chunk.entity_ids) if eid in entity_by_id]
    if len(chunk_entities) < 2:
        return []
    try:
        return relation_extractor.extract_relations(
            entities=chunk_entities, text=chunk.content, document_id=document_id
        )
    except Exception as e:
        logger.warning(f"Relation extraction failed for chunk {chunk.id[:8]}: {e}")
        return []


# ═══════════════════════════════════════════════════════════════════
# Pipeline
# ═══════════════════════════════════════════════════════════════════


def create_ingestion(ckb, or_adapter, or_key, extraction_model, k_voting=3):
    base_extractor = ClaudeEntityExtractor(
        client=or_adapter, model=extraction_model, fallback_extractor=SimpleEntityExtractor()
    )
    if ckb.entity_type_definitions:
        base_extractor.set_entity_types(ckb.entity_type_definitions)
    entity_extractor = (
        KVotingEntityExtractor(base_extractor=base_extractor, k=k_voting)
        if k_voting > 1
        else base_extractor
    )
    relation_extractor = ClaudeRelationExtractor(
        client=or_adapter, model=extraction_model, fallback_extractor=SimpleRelationExtractor()
    )
    embedding_client = openai.OpenAI(
        base_url="https://openrouter.ai/api/v1", api_key=or_key, timeout=60.0
    )
    embedding_provider = OpenAIEmbeddingProvider(client=embedding_client, model=EMBEDDING_MODEL)
    llm = ClaudeLLMProvider(client=or_adapter, model=extraction_model)
    return IngestionPipeline(
        ckb=ckb,
        entity_extractor=entity_extractor,
        relation_extractor=relation_extractor,
        embedding_provider=embedding_provider,
        entity_validator=EntityValidator(),
        normalize_entities=True,
        top_k_entities=30,
        valorize_pass=True,
        llm=llm,
    )


def parallel_ingest(pipeline, ckb, raw_text, title, sections):
    import hashlib

    from vopa.v14.models.enums import DocumentStatus

    content_hash = hashlib.sha256(raw_text.encode()).hexdigest()
    doc = ckb.register_document(
        filename=f"{title}.txt",
        title=title,
        uploaded_by="",
        language="it",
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

    # ── Stage 2: Parallel entity extraction (1000 workers) ──
    total = len([s for s in sections if s.get("content", "").strip()])
    logger.info(f"Stage 2: Parallel entity extraction ({total} sections, {MAX_WORKERS} workers)...")
    all_entities = []
    completed = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {
            pool.submit(_extract_one_section, pipeline.entity_extractor, s, doc.id): s
            for s in sections
            if s.get("content", "").strip()
        }
        for future in concurrent.futures.as_completed(futures):
            try:
                all_entities.extend(future.result())
                completed += 1
                if completed % 20 == 0 or completed == total:
                    logger.info(
                        f"  Entities: {completed}/{total} sections ({len(all_entities)} entities)"
                    )
            except Exception as e:
                completed += 1
                logger.warning(f"  Entity extraction failed: {e}")
    logger.info(f"Stage 2 done: {len(all_entities)} raw entities")

    # ── Stage 3: Reconcile + Validate (or Normalize if enabled) ──
    if pipeline.normalize_entities:
        # Skip regular reconcile — normalize does its own reconcile with schema-only entities
        logger.info("Stage 3: Skipping regular reconcile (normalize enabled)...")
        logger.info("Stage 3.6: Global entity normalization (LLM selection)...")
        enriched, reconciled = pipeline._stage_normalize_and_valorize(all_entities, parsed, doc)
        logger.info(
            f"Stage 3.6 done: {len(reconciled)} schema entities (from {len(all_entities)} raw)"
        )
    else:
        logger.info("Stage 3: Reconcile...")
        reconciled = pipeline._stage_reconcile(all_entities, doc)
        logger.info(f"Stage 3 done: {len(reconciled)} entities")
        logger.info("Stage 3.5: Validate...")
        reconciled = pipeline._stage_validate_entities(reconciled)
        logger.info(f"Stage 3.5 done: {len(reconciled)} entities")

    # ── Stage 4: Chunk (no embedding yet) ──
    logger.info("Stage 4: Chunking...")
    embedding_provider = pipeline.embedding_provider
    pipeline.embedding_provider = None
    chunks = pipeline._stage_chunk_and_index(parsed, reconciled, doc)
    pipeline.embedding_provider = embedding_provider
    logger.info(f"Stage 4 done: {len(chunks)} chunks")

    # ── Stage 4b: Parallel embeddings (1000 workers) ──
    if embedding_provider and chunks:
        logger.info(
            f"Stage 4b: Parallel embeddings ({len(chunks)} chunks, {MAX_WORKERS} workers)..."
        )

        def _embed(chunk):
            try:
                chunk.embedding = embedding_provider.embed(chunk.content[:2000])
            except Exception as e:
                logger.warning(f"Embed failed {chunk.id[:8]}: {e}")
            return chunk

        with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
            list(pool.map(_embed, chunks))
        logger.info("Stage 4b done: embeddings complete")

    # ── Stage 5: Parallel relation extraction (1000 workers) ──
    entity_by_id = {e.id: e for e in reconciled}
    qualifying = [c for c in chunks if len(set(c.entity_ids) & set(entity_by_id.keys())) >= 2]
    logger.info(f"Stage 5: Parallel relations ({len(qualifying)} chunks, {MAX_WORKERS} workers)...")
    all_raw_relations = []
    done_rel = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {
            pool.submit(
                _extract_relations_for_chunk, pipeline.relation_extractor, c, entity_by_id, doc.id
            ): c
            for c in qualifying
        }
        for future in concurrent.futures.as_completed(futures):
            try:
                all_raw_relations.extend(future.result())
                done_rel += 1
                if done_rel % 20 == 0 or done_rel == len(qualifying):
                    logger.info(
                        f"  Relations: {done_rel}/{len(qualifying)} chunks ({len(all_raw_relations)} raw)"
                    )
            except Exception:
                done_rel += 1

    # Deduplicate and persist
    seen_pairs = set()
    new_rels = 0
    for raw in all_raw_relations:
        src = ckb.find_entity_by_name(raw["source_name"])
        tgt = ckb.find_entity_by_name(raw["target_name"])
        if not src or not tgt:
            continue
        rel_type = RelationType(raw["relation_type"])
        pair_key = (src.id, tgt.id, rel_type.value)
        if pair_key in seen_pairs:
            continue
        seen_pairs.add(pair_key)
        existing = ckb.find_relation(src.id, tgt.id, rel_type)
        if existing:
            if raw["confidence"] > existing.confidence:
                existing.confidence = raw["confidence"]
            continue
        prereq_strength = (
            PrerequisiteStrength(raw["prerequisite_strength"])
            if raw.get("prerequisite_strength")
            else None
        )
        ckb.add_relation(
            Relation(
                source_entity_id=src.id,
                target_entity_id=tgt.id,
                relation_type=rel_type,
                confidence=raw["confidence"],
                evidence_text=raw.get("evidence_text", ""),
                evidence_document_id=doc.id,
                prerequisite_strength=prereq_strength,
            )
        )
        new_rels += 1
    logger.info(f"Stage 5 done: {new_rels} relations")

    # ── Stage 5.5 + 6: Co-occurrence + Hierarchy ──
    pipeline._stage_cooccurrence_relations(chunks, doc)
    logger.info("Stage 5.5 done: co-occurrence")
    pipeline._stage_update_hierarchy()
    logger.info("Stage 6 done: hierarchy")

    doc.extracted_entities_count = len(reconciled)
    doc.parsed_sections_count = len(sections)
    ckb.update_document_status(doc.id, DocumentStatus.INDEXED)
    return doc


# ═══════════════════════════════════════════════════════════════════
# Main
# ═══════════════════════════════════════════════════════════════════


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description="Fast skeleton-only pipeline test")
    parser.add_argument("--pdf", required=True)
    parser.add_argument("--pages", default="20-120")
    parser.add_argument("--output-dir", default="reports")
    parser.add_argument("--max-modules", type=int, default=5)
    parser.add_argument("--k-voting", type=int, default=3)
    parser.add_argument("--extraction-model", default=MODEL_EXTRACTION_DEFAULT)
    parser.add_argument("--generation-model", default=MODEL_GENERATION_DEFAULT)
    args = parser.parse_args()

    start_page, end_page = (int(x) for x in args.pages.split("-"))
    title = Path(args.pdf).stem.replace("_", " ")

    or_key = os.getenv("OPENROUTER_API_KEY")
    if not or_key:
        sys.exit("ERROR: OPENROUTER_API_KEY not set in .env")

    or_adapter = OpenRouterAdapter(api_key=or_key, timeout=20.0)

    # ── 1. Extract PDF ──
    logger.info(f"Extracting pages {start_page}-{end_page}...")
    sections = extract_pdf_pages(args.pdf, start_page, end_page)
    raw_text = "\n\n".join(s["content"] for s in sections)
    total_chars = sum(len(s["content"]) for s in sections)
    logger.info(f"{len(sections)} sections, {total_chars:,} chars")

    # ── 1b. Entity Type Discovery ──
    logger.info("Discovering entity types...")
    discoverer = EntityTypeDiscoverer(client=or_adapter, model=args.extraction_model)
    sample_text = "\n\n".join(s["content"] for s in sections[:10])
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

    # ── 2. Parallel Ingest ──
    ckb = CompanyKnowledgeBase()
    ckb.set_entity_type_definitions(entity_type_defs)
    ingestion = create_ingestion(
        ckb,
        or_adapter,
        or_key,
        extraction_model=args.extraction_model,
        k_voting=args.k_voting,
    )

    t0 = time.time()
    doc = parallel_ingest(ingestion, ckb, raw_text, title, sections)
    ingestion_elapsed = time.time() - t0

    stats = ckb.stats()
    logger.info(
        f"Ingestion complete: {stats['entities']} entities, {stats['relations']} relations, "
        f"{stats['chunks']} chunks in {ingestion_elapsed:.1f}s"
    )

    # ── 3. Generate SKELETON ONLY ──
    logger.info("Generating skeleton only...")
    config = CourseConfig(
        title=title,
        language="it",
        audience=Audience(role="studente", seniority=Seniority.ENTRY),
        scope=Scope(
            source_documents=[ScopeDocument(document_id=doc.id, priority=DocumentPriority.PRIMARY)]
        ),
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
        assessment=CourseAssessment(assessment_style=AssessmentStyle.MIXED, passing_score=0.7),
        output_format="full_course",
    )

    gen = CourseGenerationPipeline(
        ckb=ckb, llm=ClaudeLLMProvider(client=or_adapter, model=args.generation_model)
    )

    t1 = time.time()
    blueprint = gen.generate_blueprint(config)
    logger.info(f"Blueprint: {len(blueprint.modules)} modules")

    from vopa.v14.models.enums import BlueprintStatus

    blueprint.status = BlueprintStatus.APPROVED

    # Parallel skeleton generation (all modules at once)
    skel_gen = gen.skeleton_generator
    total_mods = len(blueprint.modules)
    modules = [None] * total_mods

    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {}
        for i, bp in enumerate(blueprint.modules):
            topic_groups = getattr(bp, "topic_groups", None)
            fut = pool.submit(skel_gen.generate_module, bp, config, i, total_mods, topic_groups)
            futures[fut] = i

        for future in concurrent.futures.as_completed(futures):
            idx = futures[future]
            try:
                modules[idx] = future.result()
                logger.info(f"  Skeleton {idx + 1}/{total_mods} done: {modules[idx].title}")
            except Exception as e:
                logger.error(f"  Skeleton {idx + 1}/{total_mods} failed: {e}")
                raise

    gen_elapsed = time.time() - t1
    logger.info(f"Generation complete: {total_mods} skeletons in {gen_elapsed:.1f}s")

    # ── 4. Save ──
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Find next number
    existing = sorted(output_dir.glob("skeleton_*_report.md"))
    nums = []
    for p in existing:
        try:
            nums.append(int(p.stem.split("_")[1]))
        except (IndexError, ValueError):
            pass
    n = max(nums, default=0) + 1

    # Save skeleton JSON
    skeleton_data = []
    for i, mod in enumerate(modules):
        mod_data = {
            "module_index": i,
            "title": mod.title,
            "beats": [
                {
                    "type": b.type.value if hasattr(b.type, "value") else str(b.type),
                    "bloom_level": b.bloom_level.value
                    if hasattr(b.bloom_level, "value")
                    else str(b.bloom_level),
                    "topic": b.topic,
                    "estimated_duration_seconds": b.estimated_duration_seconds,
                    "content_points": [
                        {"point": cp.point, "source_chunk_id": cp.source_chunk_id}
                        for cp in b.content_points
                    ]
                    if b.content_points
                    else [],
                }
                for b in mod.skeleton.beats
            ],
        }
        skeleton_data.append(mod_data)

    json_path = output_dir / f"skeleton_{n}_data.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(skeleton_data, f, indent=2, ensure_ascii=False)

    # Save report
    from collections import Counter

    report_lines = [
        f"# Skeleton Run #{n}",
        "",
        f"- **PDF**: `{args.pdf}`",
        f"- **Pages**: {start_page}-{end_page} ({len(sections)} sections)",
        f"- **Characters**: {total_chars:,}",
        f"- **Ingestion time**: {ingestion_elapsed:.1f}s",
        f"- **Generation time**: {gen_elapsed:.1f}s",
        f"- **Total time**: {ingestion_elapsed + gen_elapsed:.1f}s",
        f"- **Entity types**: {len(entity_type_defs)}",
        f"- **Entities**: {stats['entities']}",
        f"- **Relations**: {stats['relations']}",
        f"- **Chunks**: {stats['chunks']}",
        "",
        "## Entity Types",
        "",
        "| Type | bloom_default | base_type |",
        "|------|---------------|-----------|",
        *[f"| {d.name} | {d.bloom_default} | {d.base_type} |" for d in entity_type_defs],
        "",
        "## Blueprint",
        "",
    ]
    for i, bp in enumerate(blueprint.modules, 1):
        report_lines.append(
            f"{i}. **{bp.title}** — {len(bp.entity_ids)} entities, ~{bp.estimated_duration_minutes} min"
        )
    report_lines.append("")

    report_lines.append("## Skeleton Details")
    report_lines.append("")
    for i, mod in enumerate(modules, 1):
        beats = mod.skeleton.beats
        bloom_counts = Counter(
            b.bloom_level.value if hasattr(b.bloom_level, "value") else str(b.bloom_level)
            for b in beats
        )
        beat_types = [b.type.value if hasattr(b.type, "value") else str(b.type) for b in beats]
        report_lines.append(f"### Module {i}: {mod.title}")
        report_lines.append(f"- Beats: {' → '.join(beat_types)}")
        report_lines.append(
            f"- Bloom: {', '.join(f'{k}:{v}' for k, v in sorted(bloom_counts.items()))}"
        )
        for b in beats:
            bt = b.type.value if hasattr(b.type, "value") else str(b.type)
            bl = b.bloom_level.value if hasattr(b.bloom_level, "value") else str(b.bloom_level)
            topic = b.topic or "(no topic)"
            report_lines.append(f"  - [{bt}] bloom={bl} topic=_{topic}_")
            if b.content_points:
                for cp in b.content_points[:2]:
                    report_lines.append(f"    - {cp.point[:120]}")
        report_lines.append("")

    # Bloom diversity summary
    all_patterns = []
    for mod in modules:
        bloom_counts = Counter(
            b.bloom_level.value if hasattr(b.bloom_level, "value") else str(b.bloom_level)
            for b in mod.skeleton.beats
        )
        all_patterns.append(frozenset(bloom_counts.items()))
    report_lines.append(
        f"## Bloom Diversity: {len(set(all_patterns))}/{len(all_patterns)} distinct patterns"
    )
    report_lines.append("")

    # Top entities
    sorted_entities = sorted(ckb.entities.values(), key=lambda e: e.importance_score, reverse=True)
    report_lines.append("## Top Entities")
    report_lines.append("")
    report_lines.append("| # | Name | Type | Confidence |")
    report_lines.append("|---|------|------|------------|")
    for i, e in enumerate(sorted_entities[:20], 1):
        etype = e.entity_type.value if hasattr(e.entity_type, "value") else str(e.entity_type)
        report_lines.append(f"| {i} | {e.canonical_name} | {etype} | {e.confidence:.2f} |")
    report_lines.append("")

    report_md = "\n".join(report_lines)
    report_path = output_dir / f"skeleton_{n}_report.md"
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(report_md)

    print("\n" + "=" * 60)
    print(report_md)
    print("=" * 60)
    print(f"\nOutputs:\n  {report_path}\n  {json_path}")
    logger.info(f"Done! Report: {report_path}, JSON: {json_path}")


if __name__ == "__main__":
    main()
