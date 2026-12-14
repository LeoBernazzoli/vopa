"""Persistence and merge helpers for canonical project-level CKB artifacts."""

from __future__ import annotations

import io
import json
import uuid
from dataclasses import dataclass
from typing import Any

from miniopy_async import Minio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import get_settings
from backend.models.document import Document as BackendDocument
from backend.models.project import Project
from backend.models.project_knowledge import ProjectKnowledgeBase
from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.models.ckb import Chunk, Entity, EntitySource, Relation
from vopa.v14.models.ckb import Document as CKBDocument
from vopa.v14.models.enums import (
    DocumentFormat,
    PrerequisiteStrength,
    RelationType,
)
from vopa.v14.models.enums import (
    DocumentStatus as CKBStatus,
)
from vopa.v14.storage.metadata import CKBMetadata


@dataclass(slots=True)
class ProjectKnowledgeBundle:
    record: ProjectKnowledgeBase
    ckb: CompanyKnowledgeBase
    metadata: CKBMetadata


class InMemoryCKBStore:
    """Sync CKB store adapter around a preloaded project artifact."""

    def __init__(self, *, ckb_id: str, ckb: CompanyKnowledgeBase, metadata: CKBMetadata) -> None:
        self.ckb_id = ckb_id
        self.ckb = ckb
        self.metadata = metadata

    def load(self, ckb_id: str) -> tuple[CompanyKnowledgeBase, CKBMetadata]:
        if ckb_id != self.ckb_id:
            raise KeyError(f"CKB not found: {ckb_id}")
        return self.ckb, self.metadata

    def exists(self, ckb_id: str) -> bool:
        return ckb_id == self.ckb_id


async def get_project_knowledge_base(
    db: AsyncSession,
    project_id: uuid.UUID,
) -> ProjectKnowledgeBase | None:
    result = await db.execute(
        select(ProjectKnowledgeBase).where(ProjectKnowledgeBase.project_id == project_id)
    )
    return result.scalar_one_or_none()


async def load_project_knowledge_bundle(
    db: AsyncSession,
    minio_client: Minio,
    project_id: uuid.UUID,
) -> ProjectKnowledgeBundle | None:
    record = await get_project_knowledge_base(db, project_id)
    if record is None or not record.storage_path:
        return None

    settings = get_settings()
    response = await minio_client.get_object(
        settings.minio_knowledge_bucket,
        record.storage_path,
    )
    try:
        payload = json.loads((await response.read()).decode("utf-8"))
    finally:
        response.close()
        response.release()

    ckb_data = payload.get("ckb") if isinstance(payload, dict) else None
    metadata_data = payload.get("metadata") if isinstance(payload, dict) else None
    if not isinstance(ckb_data, dict):
        raise ValueError(f"Invalid canonical project knowledge artifact for project {project_id}")

    ckb = CompanyKnowledgeBase.deserialize(ckb_data)
    metadata = CKBMetadata.from_dict(metadata_data or record.metadata_json or {})
    return ProjectKnowledgeBundle(record=record, ckb=ckb, metadata=metadata)


async def persist_project_knowledge_base(
    db: AsyncSession,
    minio_client: Minio,
    project: Project,
    ckb: CompanyKnowledgeBase,
    metadata: CKBMetadata,
    document_ids: list[uuid.UUID],
    *,
    graph_name: str | None = None,
    ingestion_stats_json: dict[str, Any] | None = None,
    status: str = "ready",
) -> ProjectKnowledgeBase:
    record = await get_project_knowledge_base(db, project.id)
    next_version = 1 if record is None else int(record.version or 0) + 1
    metadata_dict = metadata.to_dict()
    storage_path = (
        f"{project.user_id}/knowledge/{project.id}/"
        f"v{next_version}_{metadata.ckb_id or f'project_{project.id}'}.json"
    )
    payload = {
        "ckb": ckb.serialize(),
        "metadata": metadata_dict,
    }
    raw = json.dumps(payload, ensure_ascii=True).encode("utf-8")

    settings = get_settings()
    await minio_client.put_object(
        bucket_name=settings.minio_knowledge_bucket,
        object_name=storage_path,
        data=io.BytesIO(raw),
        length=len(raw),
        content_type="application/json",
    )

    serialized_document_ids = [str(document_id) for document_id in document_ids]

    if record is None:
        record = ProjectKnowledgeBase(
            project_id=project.id,
            ckb_id=metadata.ckb_id,
            status=status,
            version=next_version,
            storage_path=storage_path,
            metadata_json=metadata_dict,
            document_ids=serialized_document_ids,
            graph_name=graph_name,
            ingestion_stats_json=ingestion_stats_json,
        )
        db.add(record)
    else:
        record.ckb_id = metadata.ckb_id
        record.status = status
        record.version = next_version
        record.storage_path = storage_path
        record.metadata_json = metadata_dict
        record.document_ids = serialized_document_ids
        record.graph_name = graph_name
        record.ingestion_stats_json = ingestion_stats_json

    await db.commit()
    await db.refresh(record)
    return record


def build_document_ckb_from_v15_result(
    document: BackendDocument,
    *,
    result: dict[str, Any],
    chunks: list[dict[str, Any]],
) -> CompanyKnowledgeBase:
    ckb = CompanyKnowledgeBase()
    document_id = str(document.id)
    language = document.detected_language or "it"
    ckb.documents[document_id] = CKBDocument(
        id=document_id,
        filename=document.filename,
        title=document.original_filename or document.filename,
        status=CKBStatus.INDEXED,
        format=_infer_document_format(document.filename),
        language=language,
    )
    ckb._doc_entity_index[document_id] = []

    page_to_chunk_ids: dict[int, list[str]] = {}
    for raw_chunk in chunks:
        stable_chunk_id = _stable_chunk_id(document_id, str(raw_chunk.get("chunk_id", "")))
        page = _coerce_int(raw_chunk.get("page")) or 0
        page_to_chunk_ids.setdefault(page, []).append(stable_chunk_id)

    chunk_entity_refs: dict[str, set[str]] = {}
    entity_rows = result.get("entities", []) if isinstance(result.get("entities"), list) else []
    for item in entity_rows:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "") or "").strip()
        if not name:
            continue

        entity_id = _stable_entity_id(name)
        sources = _build_entity_sources(document_id, item)
        ckb.add_entity(
            Entity(
                id=entity_id,
                canonical_name=name,
                entity_type=str(item.get("type", "concept") or "concept"),
                definition=str(item.get("definition", "") or ""),
                definition_source=document_id,
                winning_source_id=document_id,
                aliases=[
                    str(alias).strip()
                    for alias in (item.get("aliases") or [])
                    if str(alias).strip()
                ],
                sources=sources,
                confidence=float(item.get("confidence", 0.0) or 0.0),
                importance_score=float(item.get("importance_score", 0.0) or 0.0),
            )
        )

        for provenance in item.get("provenance") or []:
            if not isinstance(provenance, dict):
                continue
            page = _coerce_int(provenance.get("page")) or 0
            for chunk_id in page_to_chunk_ids.get(page, []):
                chunk_entity_refs.setdefault(chunk_id, set()).add(entity_id)

    for raw_chunk in chunks:
        raw_chunk_id = str(raw_chunk.get("chunk_id", "") or "").strip()
        if not raw_chunk_id:
            continue
        stable_chunk_id = _stable_chunk_id(document_id, raw_chunk_id)
        ckb.add_chunk(
            Chunk(
                id=stable_chunk_id,
                document_id=document_id,
                content=str(raw_chunk.get("text", "") or ""),
                section_title=_first_non_empty_text(
                    raw_chunk.get("section_id"),
                    raw_chunk.get("chapter_id"),
                ),
                page=_coerce_int(raw_chunk.get("page")),
                entity_ids=sorted(chunk_entity_refs.get(stable_chunk_id, set())),
            )
        )

    relation_rows = result.get("relations", []) if isinstance(result.get("relations"), list) else []
    for item in relation_rows:
        if not isinstance(item, dict):
            continue
        source_name = str(item.get("source_name", "") or "").strip()
        target_name = str(item.get("target_name", "") or "").strip()
        if not source_name or not target_name:
            continue
        source_entity_id = _stable_entity_id(source_name)
        target_entity_id = _stable_entity_id(target_name)
        if source_entity_id not in ckb.entities or target_entity_id not in ckb.entities:
            continue
        relation_type = _normalize_relation_type(item.get("relation_type"))
        evidence_text = str(item.get("evidence_text", "") or "")
        ckb.add_relation(
            Relation(
                id=_stable_relation_id(
                    document_id,
                    source_entity_id,
                    target_entity_id,
                    relation_type.value,
                    evidence_text,
                ),
                source_entity_id=source_entity_id,
                target_entity_id=target_entity_id,
                relation_type=relation_type,
                confidence=float(item.get("confidence", 0.0) or 0.0),
                evidence_text=evidence_text[:1000],
                evidence_document_id=document_id,
                prerequisite_strength=(
                    PrerequisiteStrength.SOFT
                    if relation_type == RelationType.PREREQUISITE
                    else None
                ),
            )
        )

    ckb.rebuild_glossary()
    return CompanyKnowledgeBase.deserialize(ckb.serialize())


def merge_document_ckb_into_project(
    project_ckb: CompanyKnowledgeBase,
    document_ckb: CompanyKnowledgeBase,
) -> CompanyKnowledgeBase:
    working = CompanyKnowledgeBase.deserialize(project_ckb.serialize())
    document_ids = list(document_ckb.documents.keys())
    if not document_ids:
        return working
    document_id = document_ids[0]
    working = remove_document_from_ckb(working, document_id)

    document = document_ckb.documents[document_id]
    working.documents[document.id] = document
    working._doc_entity_index.setdefault(document.id, [])

    entity_id_map: dict[str, str] = {}
    for entity in document_ckb.entities.values():
        source = _pick_primary_source(entity, document_id)
        merged = working.reconcile_entity(
            canonical_name=entity.canonical_name,
            entity_type=entity.entity_type,
            definition=entity.definition,
            aliases=list(entity.aliases),
            source=source,
            confidence=entity.confidence,
            source_priority="primary",
        )
        merged.importance_score = max(
            float(merged.importance_score or 0.0), float(entity.importance_score or 0.0)
        )
        merged.confidence = max(float(merged.confidence or 0.0), float(entity.confidence or 0.0))
        entity_id_map[entity.id] = merged.id

    for chunk in document_ckb.chunks.values():
        if chunk.document_id != document_id:
            continue
        working.add_chunk(
            Chunk(
                id=chunk.id,
                document_id=chunk.document_id,
                content=chunk.content,
                section_title=chunk.section_title,
                page=chunk.page,
                entity_ids=[
                    mapped_id
                    for entity_id in chunk.entity_ids
                    if (mapped_id := entity_id_map.get(entity_id))
                ],
                concept_density=chunk.concept_density,
                bloom_level_hint=chunk.bloom_level_hint,
            )
        )

    for relation in document_ckb.relations.values():
        source_entity_id = entity_id_map.get(relation.source_entity_id)
        target_entity_id = entity_id_map.get(relation.target_entity_id)
        if not source_entity_id or not target_entity_id:
            continue
        working.add_relation(
            Relation(
                id=relation.id,
                source_entity_id=source_entity_id,
                target_entity_id=target_entity_id,
                relation_type=relation.relation_type,
                confidence=relation.confidence,
                evidence_text=relation.evidence_text,
                evidence_document_id=relation.evidence_document_id,
                prerequisite_strength=relation.prerequisite_strength,
                territory=relation.territory,
                shacl_validated=relation.shacl_validated,
                blocking_violations=list(relation.blocking_violations),
                warning_violations=list(relation.warning_violations),
            )
        )

    working.rebuild_glossary()
    return CompanyKnowledgeBase.deserialize(working.serialize())


def remove_document_from_ckb(
    ckb: CompanyKnowledgeBase,
    document_id: str,
) -> CompanyKnowledgeBase:
    working = CompanyKnowledgeBase.deserialize(ckb.serialize())
    if document_id not in working.documents:
        return working

    working.documents.pop(document_id, None)
    working._doc_entity_index.pop(document_id, None)
    working._doc_priority_index.pop(document_id, None)

    removed_chunk_ids = {
        chunk_id
        for chunk_id, chunk in list(working.chunks.items())
        if chunk.document_id == document_id
    }
    for chunk_id in removed_chunk_ids:
        working.chunks.pop(chunk_id, None)

    removed_entity_ids: set[str] = set()
    for entity_id, entity in list(working.entities.items()):
        entity.sources = [source for source in entity.sources if source.document_id != document_id]
        if entity.definition_source == document_id:
            entity.definition_source = entity.sources[0].document_id if entity.sources else ""
        if entity.winning_source_id == document_id:
            entity.winning_source_id = entity.sources[0].document_id if entity.sources else None
        if not entity.sources:
            removed_entity_ids.add(entity_id)
            working.entities.pop(entity_id, None)

    for relation_id, relation in list(working.relations.items()):
        if (
            relation.evidence_document_id == document_id
            or relation.source_entity_id in removed_entity_ids
            or relation.target_entity_id in removed_entity_ids
        ):
            working.relations.pop(relation_id, None)

    for chunk in working.chunks.values():
        chunk.entity_ids = [
            entity_id for entity_id in chunk.entity_ids if entity_id in working.entities
        ]

    working.rebuild_glossary()
    return CompanyKnowledgeBase.deserialize(working.serialize())


def _pick_primary_source(entity: Entity, document_id: str) -> EntitySource:
    for source in entity.sources:
        if source.document_id == document_id:
            return source
    return EntitySource(
        document_id=document_id,
        raw_text=(entity.definition or "")[:2000],
    )


def _build_entity_sources(document_id: str, item: dict[str, Any]) -> list[EntitySource]:
    sources: list[EntitySource] = []
    for provenance in item.get("provenance") or []:
        if not isinstance(provenance, dict):
            continue
        sources.append(
            EntitySource(
                document_id=document_id,
                section=_first_non_empty_text(
                    provenance.get("section"),
                    provenance.get("heading"),
                    provenance.get("chapter_id"),
                ),
                page=_coerce_int(provenance.get("page")),
                raw_text=str(
                    provenance.get("text")
                    or provenance.get("evidence_text")
                    or item.get("definition", "")
                    or ""
                )[:2000],
            )
        )
    if sources:
        return sources
    return [
        EntitySource(
            document_id=document_id,
            raw_text=str(item.get("definition", "") or "")[:2000],
        )
    ]


def _stable_entity_id(name: str) -> str:
    import hashlib

    digest = hashlib.sha1(name.strip().lower().encode("utf-8")).hexdigest()[:16]
    return f"ent_{digest}"


def _stable_chunk_id(document_id: str, raw_chunk_id: str) -> str:
    import hashlib

    digest = hashlib.sha1(f"{document_id}:{raw_chunk_id}".encode()).hexdigest()[:16]
    return f"chk_{digest}"


def _stable_relation_id(
    document_id: str,
    source_entity_id: str,
    target_entity_id: str,
    relation_type: str,
    evidence_text: str,
) -> str:
    import hashlib

    digest = hashlib.sha1(
        f"{document_id}:{source_entity_id}:{target_entity_id}:{relation_type}:{evidence_text}".encode()
    ).hexdigest()[:16]
    return f"rel_{digest}"


def _normalize_relation_type(value: Any) -> RelationType:
    normalized = str(value or "").strip().lower()
    mapping = {
        "is_a": RelationType.IS_A,
        "prerequisite": RelationType.PREREQUISITE,
        "part_of": RelationType.PART_OF,
        "related_to": RelationType.RELATED_TO,
        "uses": RelationType.USES,
        "example_of": RelationType.EXAMPLE_OF,
        "causes": RelationType.CAUSES,
        "contrasts_with": RelationType.CONTRASTS_WITH,
    }
    return mapping.get(normalized, RelationType.RELATED_TO)


def _infer_document_format(filename: str) -> DocumentFormat:
    lower = (filename or "").lower()
    if lower.endswith(".docx"):
        return DocumentFormat.DOCX
    if lower.endswith(".md"):
        return DocumentFormat.MD
    if lower.endswith(".html") or lower.endswith(".htm"):
        return DocumentFormat.HTML
    if lower.endswith(".txt"):
        return DocumentFormat.TXT
    return DocumentFormat.PDF


def _coerce_int(value: Any) -> int | None:
    try:
        if value is None or value == "":
            return None
        return int(value)
    except (TypeError, ValueError):
        return None


def _first_non_empty_text(*values: Any) -> str | None:
    for value in values:
        text = str(value or "").strip()
        if text:
            return text
    return None
