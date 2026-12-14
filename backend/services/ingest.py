"""Document ingestion service — official V15.3 extraction pipeline.

Downloads the document from MinIO, runs the V15.3 extractor
(`scripts/experiments/vopa15/extract.py`), persists image assets, transfers
entities/relations/chunks to FalkorDB, then updates PostgreSQL document stats.
"""

import asyncio
import json
import os
import re
import subprocess
import sys
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import redis.asyncio as aioredis
import structlog
from miniopy_async import Minio
from sqlalchemy import delete, select, update

from backend.config import get_settings
from backend.database import async_session_factory
from backend.models.document import Document
from backend.models.document_image_asset import DocumentImageAsset
from backend.models.enums import DocumentStatus
from backend.models.project import Project, ProjectDocument
from backend.services import falkordb as fdb
from backend.services import storage as storage_svc
from backend.services.image_pipeline import (
    extract_pdf_images_canonical,
    extract_pdf_page_text_context,
)
from backend.services.project_knowledge_store import (
    build_document_ckb_from_v15_result,
    load_project_knowledge_bundle,
    merge_document_ckb_into_project,
    persist_project_knowledge_base,
)
from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.storage.metadata import CKBMetadata

logger = structlog.get_logger(__name__)

PIPELINE_VERSION = "15.3"

# ISO 639-1 → PostgreSQL full-text search configuration
_LANG_TO_FTS: dict[str, str] = {
    "it": "italian",
    "en": "english",
    "de": "german",
    "fr": "french",
    "es": "spanish",
    "pt": "portuguese",
    "nl": "dutch",
    "ru": "russian",
    "sv": "swedish",
    "da": "danish",
    "fi": "finnish",
    "no": "norwegian",
    "ro": "romanian",
    "hu": "hungarian",
    "tr": "turkish",
}


class _AllowAllPolicy:
    """Permissive serving policy for the extraction phase.

    The default CKB policy filters entities that haven't passed SHACL
    validation, which would break reconciliation during ingestion.
    """

    def is_servable(self, **kwargs):  # noqa: ARG002
        return type("D", (), {"servable": True})()


async def _publish_progress(
    redis: aioredis.Redis,
    document_id: str,
    step: str,
    progress: float,
    message: str,
) -> None:
    """Publish a progress event to Redis Pub/Sub channel ``document:{id}:progress``."""
    await redis.publish(
        f"document:{document_id}:progress",
        json.dumps(
            {
                "step": step,
                "progress": progress,
                "message": message,
                "timestamp": datetime.now(UTC).isoformat(),
            }
        ),
    )


def _run_v15_extraction_sync(
    *,
    filepath: str,
    api_key: str,
    tag: str,
    image_model: str,
    relation_quality_mode: str = "b",
) -> tuple[dict, Path]:
    """Run scripts/experiments/vopa15/extract.py and return parsed result + output path."""
    extract_script = (
        Path(__file__).resolve().parents[2] / "scripts" / "experiments" / "vopa15" / "extract.py"
    )
    if not extract_script.exists():
        raise RuntimeError(f"V15 extractor script not found: {extract_script}")

    env = os.environ.copy()
    env["OPENROUTER_API_KEY"] = api_key
    project_root = Path(__file__).resolve().parents[2]
    pythonpath = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{project_root}:{project_root / 'src'}:{pythonpath}".strip(":")

    cmd = [
        sys.executable,
        str(extract_script),
        "--text",
        filepath,
        "--tag",
        tag,
        "--models",
        "gemini-flash",
        "--strategies",
        "group-5",
        "--min-votes",
        "1",
        "--relations",
        "--relation-quality-mode",
        relation_quality_mode,
        "--image-model",
        image_model,
    ]
    proc = subprocess.run(
        cmd,
        cwd=str(project_root),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            "v15_extract_failed rc="
            f"{proc.returncode}\nSTDOUT:\n{proc.stdout[-3000:]}\nSTDERR:\n{proc.stderr[-3000:]}"
        )

    output_match = re.search(r"Output:\s+(.+extraction_[^\s]+\.json)", proc.stdout)
    output_path: Path | None = None
    if output_match:
        output_path = Path(output_match.group(1).strip())
    if output_path is None or not output_path.exists():
        run_root = project_root / "artifacts" / "runs"
        candidates = sorted(
            run_root.glob(f"run_*/extraction_{tag}.json"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if candidates:
            output_path = candidates[0]
    if output_path is None or not output_path.exists():
        raise RuntimeError(f"v15_extract_output_not_found. stdout_tail={proc.stdout[-1200:]}")

    result = json.loads(output_path.read_text(encoding="utf-8"))
    return result, output_path


def _build_page_chunks_from_pdf_text(filepath: str) -> list[dict]:
    """Create lightweight chunk nodes from PDF page text for retrieval context."""
    page_text = extract_pdf_page_text_context(
        filepath, max_chars_per_page=3200, include_neighbors=False
    )
    chunks: list[dict] = []
    for page in sorted(page_text.keys()):
        text = (page_text.get(page) or "").strip()
        if not text:
            continue
        chunks.append(
            {
                "chunk_id": f"page_{page}",
                "text": text[:5000],
                "page": int(page),
                "chapter_id": "",
                "section_id": "",
            }
        )
    return chunks


def _build_text_chunks_fallback(filepath: str, suffix: str) -> list[dict]:
    """Fallback chunk builder for non-PDF documents."""
    text = ""
    if suffix.lower() in {".txt", ".md", ".html", ".htm"}:
        try:
            text = Path(filepath).read_text(encoding="utf-8", errors="ignore")
        except Exception:
            text = ""
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    chunks: list[dict] = []
    chunk_size = 3500
    for idx, start in enumerate(range(0, len(text), chunk_size), start=1):
        part = text[start : start + chunk_size]
        if not part.strip():
            continue
        chunks.append(
            {
                "chunk_id": f"chunk_{idx}",
                "text": part,
                "page": 0,
                "chapter_id": "",
                "section_id": "",
            }
        )
    return chunks


async def _transfer_v15_result_to_falkordb(
    *,
    result: dict,
    doc_id: str,
    chunks: list[dict],
    image_assets: list[dict] | None = None,
) -> dict:
    """Transfer v15 result JSON into FalkorDB."""
    try:
        await asyncio.to_thread(fdb.delete_graph, doc_id)
    except Exception:
        pass
    graph_name = await asyncio.to_thread(fdb.create_graph, doc_id)

    page_to_chunk_ids: dict[int, list[str]] = {}
    for ch in chunks:
        page = int(ch.get("page", 0) or 0)
        page_to_chunk_ids.setdefault(page, []).append(str(ch["chunk_id"]))
        try:
            await asyncio.to_thread(fdb.add_chunk, graph_name, ch)
        except Exception as exc:
            logger.warning("chunk_store_failed", chunk_id=ch.get("chunk_id"), error=str(exc)[:200])

    entities = result.get("entities", []) if isinstance(result.get("entities", []), list) else []
    entity_lookup: dict[str, str] = {}
    for e in entities:
        if not isinstance(e, dict):
            continue
        name = str(e.get("name", "")).strip()
        if not name:
            continue
        prov = e.get("provenance", [])
        chunk_ids: list[str] = []
        if isinstance(prov, list):
            seen = set()
            for p in prov:
                if not isinstance(p, dict):
                    continue
                page = int(p.get("page", 0) or 0)
                for cid in page_to_chunk_ids.get(page, []):
                    if cid not in seen:
                        seen.add(cid)
                        chunk_ids.append(cid)
        try:
            await asyncio.to_thread(
                fdb.add_entity,
                graph_name,
                {
                    "name": name,
                    "type": str(e.get("type", "concept")),
                    "definition": str(e.get("definition", "") or "")[:2000],
                    "aliases": e.get("aliases", [])
                    if isinstance(e.get("aliases", []), list)
                    else [],
                    "confidence": float(e.get("confidence", 0.7) or 0.7),
                    "importance_score": float(e.get("importance_score", 0.0) or 0.0),
                    "chunk_ids": chunk_ids,
                },
            )
            entity_lookup[name.lower()] = name
        except Exception as exc:
            logger.warning("entity_store_failed", entity=name, error=str(exc)[:200])

    relations = result.get("relations", []) if isinstance(result.get("relations", []), list) else []
    for r in relations:
        if not isinstance(r, dict):
            continue
        source = str(r.get("source_name", "")).strip()
        target = str(r.get("target_name", "")).strip()
        if not source or not target:
            continue
        try:
            await asyncio.to_thread(
                fdb.add_relation,
                graph_name,
                {
                    "source": source,
                    "target": target,
                    "type": str(r.get("relation_type", "related_to")),
                    "evidence_text": str(r.get("evidence_text", "") or "")[:1000],
                    "confidence": float(r.get("confidence", 0.7) or 0.7),
                },
            )
        except Exception as exc:
            logger.warning(
                "relation_store_failed", source=source, target=target, error=str(exc)[:200]
            )

    if image_assets:
        created_from_image: set[str] = set()
        for image in image_assets:
            try:
                await asyncio.to_thread(
                    fdb.add_image,
                    graph_name,
                    {
                        "image_id": image["image_id"],
                        "description": image.get("description_short", ""),
                        "page": image.get("page", 0),
                        "storage_path": image.get("minio_path", ""),
                        "ocr_text": image.get("ocr_text", ""),
                        "visual_type": image.get("visual_type", "other"),
                        "confidence": image.get("analysis_confidence", 0.0),
                        "decorative_candidate": image.get("decorative_candidate", False),
                    },
                )
            except Exception as exc:
                logger.warning(
                    "image_store_failed", image_id=image.get("image_id"), error=str(exc)[:200]
                )
                continue

            for raw_name in image.get("candidate_entities", []):
                entity_name = str(raw_name).strip()
                if not entity_name:
                    continue
                canonical_name = entity_lookup.get(entity_name.lower())
                if canonical_name is None:
                    canonical_name = entity_name[:160]
                    key = canonical_name.lower()
                    if key not in created_from_image:
                        try:
                            await asyncio.to_thread(
                                fdb.add_entity,
                                graph_name,
                                {
                                    "name": canonical_name,
                                    "type": "image_concept",
                                    "definition": (image.get("description_short") or "")[:600],
                                    "aliases": [],
                                    "confidence": float(image.get("analysis_confidence", 0.45)),
                                    "importance_score": 0.2,
                                    "chunk_ids": [],
                                },
                            )
                        except Exception as exc:
                            logger.warning(
                                "image_entity_store_failed",
                                image_id=image.get("image_id"),
                                entity=canonical_name,
                                error=str(exc)[:200],
                            )
                            continue
                        created_from_image.add(key)
                        entity_lookup[key] = canonical_name
                    else:
                        canonical_name = entity_lookup.get(key, canonical_name)

                try:
                    await asyncio.to_thread(
                        fdb.add_image_entity_link,
                        graph_name,
                        image_id=image["image_id"],
                        entity_name=canonical_name,
                        relation_type="ILLUSTRATES",
                        confidence=float(image.get("analysis_confidence", 0.5)),
                    )
                except Exception as exc:
                    logger.warning(
                        "image_entity_link_failed",
                        image_id=image.get("image_id"),
                        entity=canonical_name,
                        error=str(exc)[:200],
                    )

    stats = await asyncio.to_thread(fdb.get_graph_stats, doc_id)
    return {**stats, "graph_name": graph_name}


def _run_pipeline_sync(
    filepath: str,
    doc_title: str,
    api_key: str,
    model: str,
) -> "CompanyKnowledgeBase":
    """Run the V14 ingestion pipeline synchronously (called via asyncio.to_thread).

    Returns the populated CKB with entities, relations and chunks.
    """
    import logging as _logging

    # Enable V14 pipeline logging so we can see progress in worker stdout
    _logging.basicConfig(
        level=_logging.INFO,
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
        force=True,
    )

    from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
    from vopa.v14.ingestion.adaptive_parser import AdaptiveParser
    from vopa.v14.ingestion.llm_entity_extractor import LLMEntityExtractor
    from vopa.v14.ingestion.llm_relation_extractor import LLMRelationExtractor
    from vopa.v14.ingestion.pipeline import IngestionPipeline, SimpleEntityExtractor
    from vopa.v14.llm.openrouter_provider import OpenRouterLLMProvider

    llm = OpenRouterLLMProvider(api_key=api_key, model=model)
    ckb = CompanyKnowledgeBase(serving_policy_enforcer=_AllowAllPolicy())
    entity_extractor = LLMEntityExtractor(
        llm=llm,
        fallback_extractor=SimpleEntityExtractor(),
    )
    relation_extractor = LLMRelationExtractor(llm=llm)
    parser = AdaptiveParser()

    pipeline = IngestionPipeline(
        ckb=ckb,
        parser=parser,
        entity_extractor=entity_extractor,
        relation_extractor=relation_extractor,
        llm=llm,
    )
    pipeline.ingest_file(filepath, title=doc_title, language="it")
    return ckb


def _build_page_context_map(ckb: "CompanyKnowledgeBase") -> dict[int, dict]:
    """Build lightweight page->context mapping from extracted chunks."""
    context_by_page: dict[int, dict] = {}
    for chunk in ckb.chunks.values():
        page = getattr(chunk, "page", None)
        if not page:
            continue
        entry = context_by_page.setdefault(
            int(page),
            {"heading": "", "chapter_id": "", "section_id": "", "nearby_text_window": ""},
        )
        section_title = str(getattr(chunk, "section_title", "") or "").strip()
        if section_title and not entry["heading"]:
            entry["heading"] = section_title[:1000]
        text = str(getattr(chunk, "content", "") or "").strip()
        if text and len(entry["nearby_text_window"]) < 2000:
            if entry["nearby_text_window"]:
                entry["nearby_text_window"] += "\n"
            entry["nearby_text_window"] += text[:800]
    return context_by_page


async def _persist_image_assets_from_v15_report(
    *,
    doc_id: str,
    user_id: uuid.UUID,
    tmp_path: str,
    minio_client: Minio,
    image_report_path: Path | None,
) -> list[dict]:
    """Persist image assets using v15 image report + deterministic canonical extraction."""
    if image_report_path is None or not image_report_path.exists():
        return []
    if Path(tmp_path).suffix.lower() != ".pdf":
        return []

    report = json.loads(image_report_path.read_text(encoding="utf-8"))
    rows = report.get("results", []) if isinstance(report.get("results", []), list) else []
    row_by_image_id = {
        str(r.get("image_id")): r
        for r in rows
        if isinstance(r, dict) and str(r.get("image_id", "")).strip()
    }

    canonical_images, _ = await asyncio.to_thread(extract_pdf_images_canonical, tmp_path)
    if not canonical_images:
        return []

    artifact_dir = (
        Path("artifacts/runs")
        / f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{doc_id[:8]}"
        / "images"
    )
    artifact_dir.mkdir(parents=True, exist_ok=True)
    image_assets: list[dict] = []

    for asset in canonical_images:
        occ0 = asset.occurrences[0] if asset.occurrences else None
        if occ0 is None:
            continue
        page = int(occ0.page or 0)
        report_row = row_by_image_id.get(asset.image_id, {})
        minio_image_path = await storage_svc.upload_document_image(
            minio_client,
            asset.content_bytes,
            user_id=user_id,
            document_id=uuid.UUID(doc_id),
            page=page,
            image_id=asset.image_id,
            content_type=asset.mime_type,
            ext=asset.ext,
        )
        artifact_path = artifact_dir / f"{asset.image_id}.{asset.ext}"
        artifact_path.write_bytes(asset.content_bytes)

        image_assets.append(
            {
                "image_id": asset.image_id,
                "page": page,
                "image_index": int(occ0.image_index or 0),
                "chapter_id": None,
                "section_id": None,
                "heading": None,
                "sha256": asset.sha256,
                "phash": asset.phash,
                "occurrence_count": len(asset.occurrences),
                "occurrences": [
                    {
                        "page": int(o.page or 0),
                        "image_index": int(o.image_index or 0),
                        "xref": int(o.xref or 0),
                        "bbox": o.bbox,
                        "chapter_id": None,
                        "section_id": None,
                        "heading": None,
                    }
                    for o in asset.occurrences
                ],
                "decorative_candidate": bool(asset.decorative_candidate),
                "minio_path": minio_image_path,
                "artifact_path": str(artifact_path),
                "mime_type": asset.mime_type,
                "width": asset.width,
                "height": asset.height,
                "analysis_model": report.get("image_model"),
                "analysis_version": "v15.3",
                "analysis_status": "completed",
                "analysis_confidence": float(report_row.get("confidence", 0.0) or 0.0),
                "visual_type": str(report_row.get("visual_type", "other") or "other"),
                "description_short": str(report_row.get("description_short", "") or ""),
                "description_detailed": str(report_row.get("description_detailed", "") or ""),
                "ocr_text": str(report_row.get("ocr_text", "") or ""),
                "candidate_entities": report_row.get("candidate_entities", []),
                "analysis_warnings": report_row.get("warnings", []),
                "nearby_text_window": str(report_row.get("nearby_text_window", "") or ""),
            }
        )

    async with async_session_factory() as session:
        await session.execute(
            delete(DocumentImageAsset).where(DocumentImageAsset.document_id == uuid.UUID(doc_id))
        )
        session.add_all(
            [
                DocumentImageAsset(
                    document_id=uuid.UUID(doc_id),
                    user_id=user_id,
                    image_id=item["image_id"],
                    page=item["page"],
                    image_index=item["image_index"],
                    chapter_id=item["chapter_id"],
                    section_id=item["section_id"],
                    heading=item["heading"],
                    sha256=item["sha256"],
                    phash=item["phash"],
                    occurrence_count=item["occurrence_count"],
                    occurrences=item["occurrences"],
                    decorative_candidate=item["decorative_candidate"],
                    minio_path=item["minio_path"],
                    artifact_path=item["artifact_path"],
                    mime_type=item["mime_type"],
                    width=item["width"],
                    height=item["height"],
                    analysis_model=item["analysis_model"],
                    analysis_version=item["analysis_version"],
                    analysis_status=item["analysis_status"],
                    analysis_confidence=item["analysis_confidence"],
                    visual_type=item["visual_type"],
                    description_short=item["description_short"],
                    description_detailed=item["description_detailed"],
                    ocr_text=item["ocr_text"],
                    candidate_entities=item["candidate_entities"],
                    analysis_warnings=item["analysis_warnings"],
                    nearby_text_window=item["nearby_text_window"],
                )
                for item in image_assets
            ]
        )
        await session.commit()

    return image_assets


async def _transfer_ckb_to_falkordb(
    ckb: "CompanyKnowledgeBase",
    doc_id: str,
    image_assets: list[dict] | None = None,
) -> dict:
    """Transfer CKB in-memory results to FalkorDB and return graph stats."""
    # Delete existing graph if present (e.g. reprocessing)
    try:
        await asyncio.to_thread(fdb.delete_graph, doc_id)
    except Exception:
        pass  # graph didn't exist yet
    graph_name = await asyncio.to_thread(fdb.create_graph, doc_id)

    # Entities
    entity_lookup: dict[str, str] = {}
    for entity in ckb.entities.values():
        chunk_ids = [str(cid) for cid, c in ckb.chunks.items() if entity.id in c.entity_ids]
        entity_name = entity.canonical_name
        etype = entity.entity_type
        try:
            await asyncio.to_thread(
                fdb.add_entity,
                graph_name,
                {
                    "name": entity_name,
                    "type": etype.value if hasattr(etype, "value") else str(etype),
                    "definition": (entity.definition or "")[:2000],
                    "aliases": entity.aliases or [],
                    "confidence": float(entity.confidence),
                    "importance_score": float(entity.importance_score),
                    "chunk_ids": chunk_ids,
                },
            )
            entity_lookup[entity_name.lower()] = entity_name
        except Exception as exc:
            logger.warning("entity_store_failed", entity=entity_name, error=str(exc)[:200])

    # Relations
    for relation in ckb.relations.values():
        source = ckb.entities.get(relation.source_entity_id)
        target = ckb.entities.get(relation.target_entity_id)
        if not source or not target:
            continue
        try:
            await asyncio.to_thread(
                fdb.add_relation,
                graph_name,
                {
                    "source": source.canonical_name,
                    "target": target.canonical_name,
                    "type": relation.relation_type.value,
                    "evidence_text": (relation.evidence_text or "")[:1000],
                    "confidence": float(relation.confidence),
                },
            )
        except Exception as exc:
            logger.warning("relation_store_failed", error=str(exc)[:200])

    # Chunks
    for chunk in ckb.chunks.values():
        try:
            await asyncio.to_thread(
                fdb.add_chunk,
                graph_name,
                {
                    "chunk_id": str(chunk.id),
                    "text": (chunk.content or "")[:5000],
                    "page": chunk.page or 0,
                    "chapter_id": str(chunk.section_title or ""),
                    "section_id": "",
                },
            )
        except Exception as exc:
            logger.warning("chunk_store_failed", chunk_id=chunk.id, error=str(exc)[:200])

    # Images and image->entity links
    if image_assets:
        created_from_image: set[str] = set()
        for image in image_assets:
            try:
                await asyncio.to_thread(
                    fdb.add_image,
                    graph_name,
                    {
                        "image_id": image["image_id"],
                        "description": image.get("description_short", ""),
                        "page": image.get("page", 0),
                        "storage_path": image.get("minio_path", ""),
                        "ocr_text": image.get("ocr_text", ""),
                        "visual_type": image.get("visual_type", "other"),
                        "confidence": image.get("analysis_confidence", 0.0),
                        "decorative_candidate": image.get("decorative_candidate", False),
                    },
                )
            except Exception as exc:
                logger.warning(
                    "image_store_failed", image_id=image.get("image_id"), error=str(exc)[:200]
                )
                continue

            for raw_name in image.get("candidate_entities", []):
                entity_name = str(raw_name).strip()
                if not entity_name:
                    continue
                canonical_name = entity_lookup.get(entity_name.lower())
                if canonical_name is None:
                    canonical_name = entity_name[:160]
                    key = canonical_name.lower()
                    if key not in created_from_image:
                        try:
                            await asyncio.to_thread(
                                fdb.add_entity,
                                graph_name,
                                {
                                    "name": canonical_name,
                                    "type": "image_concept",
                                    "definition": (image.get("description_short") or "")[:600],
                                    "aliases": [],
                                    "confidence": float(image.get("analysis_confidence", 0.45)),
                                    "importance_score": 0.2,
                                    "chunk_ids": [],
                                },
                            )
                        except Exception as exc:
                            logger.warning(
                                "image_entity_store_failed",
                                image_id=image.get("image_id"),
                                entity=canonical_name,
                                error=str(exc)[:200],
                            )
                            continue
                        created_from_image.add(key)
                        entity_lookup[key] = canonical_name
                    else:
                        canonical_name = entity_lookup.get(key, canonical_name)

                try:
                    await asyncio.to_thread(
                        fdb.add_image_entity_link,
                        graph_name,
                        image_id=image["image_id"],
                        entity_name=canonical_name,
                        relation_type="ILLUSTRATES",
                        confidence=float(image.get("analysis_confidence", 0.5)),
                    )
                except Exception as exc:
                    logger.warning(
                        "image_entity_link_failed",
                        image_id=image.get("image_id"),
                        entity=canonical_name,
                        error=str(exc)[:200],
                    )

    stats = await asyncio.to_thread(fdb.get_graph_stats, doc_id)
    return {**stats, "graph_name": graph_name}


async def _refresh_project_knowledge_bases(
    *,
    session,
    minio_client: Minio,
    document_id: uuid.UUID,
    v15_result: dict[str, Any],
    chunks: list[dict[str, Any]],
    pipeline_version: str,
    ingestion_stats: dict[str, Any],
) -> int:
    document = await session.get(Document, document_id)
    if document is None:
        raise ValueError(f"Document {document_id} not found while refreshing project CKB")

    project_rows = await session.execute(
        select(Project)
        .join(ProjectDocument, Project.id == ProjectDocument.project_id)
        .where(ProjectDocument.document_id == document_id)
    )
    projects = list(project_rows.scalars().all())
    if not projects:
        return 0

    document_ckb = build_document_ckb_from_v15_result(
        document,
        result=v15_result,
        chunks=chunks,
    )

    for project in projects:
        existing_bundle = await load_project_knowledge_bundle(session, minio_client, project.id)
        base_ckb = existing_bundle.ckb if existing_bundle is not None else CompanyKnowledgeBase()
        merged_ckb = merge_document_ckb_into_project(base_ckb, document_ckb)

        ready_docs_result = await session.execute(
            select(Document.id)
            .join(ProjectDocument, Document.id == ProjectDocument.document_id)
            .where(
                ProjectDocument.project_id == project.id,
                Document.status == DocumentStatus.READY.value,
            )
        )
        ready_document_ids = [row[0] for row in ready_docs_result.all()]
        metadata = CKBMetadata.from_ckb(
            merged_ckb,
            ckb_id=f"project_{project.id}",
            name=f"project_{project.id}",
            source_filename=f"{len(ready_document_ids)} project documents",
            parser_used="v15_project_ingestion",
            extraction_model=pipeline_version,
        )
        await persist_project_knowledge_base(
            session,
            minio_client,
            project,
            merged_ckb,
            metadata,
            ready_document_ids,
            graph_name=f"project_{project.id}",
            ingestion_stats_json={
                **dict(ingestion_stats or {}),
                "updated_from_document_id": str(document_id),
                "project_document_count": len(ready_document_ids),
                "pipeline_version": pipeline_version,
            },
        )

    return len(projects)


async def run_ingestion_pipeline(
    document_id: str, pipeline_version: str = PIPELINE_VERSION
) -> dict:
    """Orchestrate the full pipeline v15.3 for a single document.

    Called by the ARQ worker via ``backend.worker.process_document``.
    Returns a dict with ``status`` and graph stats on success, or
    ``status: "error"`` on failure.
    """
    settings = get_settings()
    redis = aioredis.from_url(settings.redis_url, decode_responses=True)
    doc_id = str(document_id)
    tmp_path: str | None = None
    image_assets: list[dict] = []

    try:
        # ----- Load document & mark as processing -----
        async with async_session_factory() as session:
            result = await session.execute(select(Document).where(Document.id == uuid.UUID(doc_id)))
            doc = result.scalar_one_or_none()
            if doc is None:
                raise ValueError(f"Document {doc_id} not found")

            doc.status = DocumentStatus.PROCESSING.value
            doc.processing_started_at = datetime.now(UTC)
            doc.pipeline_version = pipeline_version or PIPELINE_VERSION
            await session.commit()

            # Capture fields before session closes
            minio_path = doc.minio_path
            doc_filename = doc.filename or "document.pdf"
            doc_user_id = doc.user_id
            doc_mime = doc.mime_type or ""

        await _publish_progress(redis, doc_id, "start", 0.0, "Pipeline started")

        # ----- Download file from MinIO to temp -----
        await _publish_progress(redis, doc_id, "downloading", 0.05, "Downloading document")
        minio_client = Minio(
            settings.minio_endpoint,
            access_key=settings.minio_access_key,
            secret_key=settings.minio_secret_key,
            secure=getattr(settings, "minio_secure", False),
        )
        response = await minio_client.get_object(settings.minio_documents_bucket, minio_path)
        file_bytes = await response.read()
        response.close()
        response.release()

        suffix = os.path.splitext(doc_filename)[1] or ".pdf"
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
        tmp.write(file_bytes)
        tmp.close()
        tmp_path = tmp.name

        logger.info("document_downloaded", document_id=doc_id, size=len(file_bytes), path=tmp_path)

        # ----- Run V15.3 extraction pipeline (official path for new uploads) -----
        await _publish_progress(
            redis, doc_id, "v15_extract", 0.10, "Running V15.3 extraction pipeline"
        )
        v15_tag = f"doc_{doc_id.replace('-', '')[:12]}"
        v15_result, v15_output_path = await asyncio.to_thread(
            _run_v15_extraction_sync,
            filepath=tmp_path,
            api_key=settings.openrouter_api_key,
            tag=v15_tag,
            image_model=settings.vision_analysis_model,
            relation_quality_mode="b",
        )
        entity_count = len(
            v15_result.get("entities", [])
            if isinstance(v15_result.get("entities", []), list)
            else []
        )
        relation_count = len(
            v15_result.get("relations", [])
            if isinstance(v15_result.get("relations", []), list)
            else []
        )
        logger.info(
            "v15_pipeline_finished",
            document_id=doc_id,
            entities=entity_count,
            relations=relation_count,
            output=str(v15_output_path),
        )

        # ----- Persist image assets from V15 report (if available) -----
        is_pdf = suffix.lower() == ".pdf" or "pdf" in doc_mime.lower()
        image_report_path = None
        image_report_name = (
            v15_result.get("config", {}).get("image_analysis_file")
            if isinstance(v15_result.get("config", {}), dict)
            else None
        )
        if image_report_name:
            candidate = v15_output_path.parent / str(image_report_name)
            if candidate.exists():
                image_report_path = candidate

        if is_pdf and image_report_path is not None:
            await _publish_progress(
                redis, doc_id, "images_persist", 0.72, "Persisting image assets"
            )
            image_assets = await _persist_image_assets_from_v15_report(
                doc_id=doc_id,
                user_id=doc_user_id,
                tmp_path=tmp_path,
                minio_client=minio_client,
                image_report_path=image_report_path,
            )

        # ----- Build chunk nodes for retrieval context -----
        if is_pdf:
            chunks = await asyncio.to_thread(_build_page_chunks_from_pdf_text, tmp_path)
        else:
            chunks = await asyncio.to_thread(_build_text_chunks_fallback, tmp_path, suffix)
        chunk_count = len(chunks)

        await _publish_progress(
            redis,
            doc_id,
            "pipeline_done",
            0.80,
            f"Extracted {entity_count} entities, {relation_count} relations, {chunk_count} chunks",
        )

        # ----- Transfer V15 result → FalkorDB -----
        await _publish_progress(redis, doc_id, "storing", 0.85, "Storing knowledge graph")
        result_stats = await _transfer_v15_result_to_falkordb(
            result=v15_result,
            doc_id=doc_id,
            chunks=chunks,
            image_assets=image_assets,
        )
        graph_name = result_stats.pop("graph_name")
        await _publish_progress(redis, doc_id, "stored", 0.95, "Knowledge graph stored")

        # ----- Finalise document record -----
        classification = (
            v15_result.get("classification", {})
            if isinstance(v15_result.get("classification", {}), dict)
            else {}
        )
        detected_lang = str(classification.get("language", "it") or "it")
        search_lang = _LANG_TO_FTS.get(detected_lang, "simple")
        image_count = result_stats["image_count"]
        successful_analyses = sum(
            1 for img in image_assets if (img.get("analysis_confidence") or 0) > 0
        )
        image_analysis_success_rate = (
            successful_analyses / len(image_assets) if image_assets else 1.0
        )

        async with async_session_factory() as session:
            await session.execute(
                update(Document)
                .where(Document.id == uuid.UUID(doc_id))
                .values(
                    status=DocumentStatus.READY.value,
                    falkordb_graph_id=graph_name,
                    entity_count=result_stats["entity_count"],
                    relation_count=result_stats["relation_count"],
                    chunk_count=result_stats["chunk_count"],
                    image_count=image_count,
                    classification=classification,
                    detected_language=detected_lang,
                    search_language=search_lang,
                    processed_at=datetime.now(UTC),
                )
            )
            await session.commit()

        await _publish_progress(
            redis,
            doc_id,
            "project_ckb",
            0.97,
            "Persisting canonical project knowledge",
        )
        async with async_session_factory() as session:
            project_ckb_count = await _refresh_project_knowledge_bases(
                session=session,
                minio_client=minio_client,
                document_id=uuid.UUID(doc_id),
                v15_result=v15_result,
                chunks=chunks,
                pipeline_version=pipeline_version or PIPELINE_VERSION,
                ingestion_stats={
                    **result_stats,
                    "image_count": image_count,
                },
            )

        await _publish_progress(redis, doc_id, "done", 1.0, "Pipeline complete")
        logger.info(
            "pipeline_complete",
            document_id=doc_id,
            image_assets=len(image_assets),
            image_analysis_success_rate=image_analysis_success_rate,
            project_ckb_updates=project_ckb_count,
            **result_stats,
        )
        return {
            "status": "ready",
            **result_stats,
            "image_assets": len(image_assets),
            "image_analysis_success_rate": image_analysis_success_rate,
            "project_ckb_updates": project_ckb_count,
        }

    except Exception as exc:
        logger.error("pipeline_failed", document_id=doc_id, error=str(exc))
        await _publish_progress(redis, doc_id, "error", -1, str(exc))

        async with async_session_factory() as session:
            await session.execute(
                update(Document)
                .where(Document.id == uuid.UUID(doc_id))
                .values(
                    status=DocumentStatus.ERROR.value,
                    error_message=str(exc)[:2000],
                )
            )
            await session.commit()

        return {"status": "error", "error": str(exc)}

    finally:
        await redis.aclose()
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)
