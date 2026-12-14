"""Backend tool wrappers for LangChain/editor runtimes."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.document import Document
from backend.models.enums import DocumentStatus
from backend.models.project import ProjectDocument
from backend.services.editor_runtime import (
    apply_presentation_patch as runtime_apply_presentation_patch,
)
from backend.services.editor_runtime import (
    get_module_projection as runtime_get_module_projection,
)
from backend.services.editor_runtime import (
    get_section_projection as runtime_get_section_projection,
)
from backend.services.editor_runtime import (
    replace_module_projection_notes as runtime_replace_module_projection_notes,
)
from backend.services.editor_runtime import (
    replace_module_projection_speaker_notes as runtime_replace_module_projection_speaker_notes,
)
from backend.services.falkordb import (
    get_chunks,
    get_entities,
    get_image_evidence,
    get_relations,
)
from backend.services.graphrag import query_kg
from backend.services.material_canonical_store import (
    get_material_canonical_state as load_material_canonical_state,
)
from backend.services.material_generation_runtime import (
    _stable_chunk_id,
    _stable_entity_id,
)
from backend.services.material_generation_runtime import (
    apply_material_course_edit as runtime_apply_material_course_edit,
)
from backend.services.material_generation_runtime import (
    get_material_beat_image_candidates as runtime_get_material_beat_image_candidates,
)


async def get_project_knowledge_summary(
    db: AsyncSession,
    project_id: uuid.UUID,
) -> dict[str, Any]:
    graph_documents = await _load_project_graph_documents(db, project_id)
    graph_names = [item["graph_name"] for item in graph_documents]
    entities = await asyncio.to_thread(get_entities, graph_names)
    relations = await asyncio.to_thread(get_relations, graph_names)
    chunks = await asyncio.to_thread(get_chunks, graph_names)
    return {
        "project_id": str(project_id),
        "document_count": len(graph_documents),
        "entity_count": len(entities),
        "relation_count": len(relations),
        "chunk_count": len(chunks),
        "top_entities": [
            {
                "name": item.get("name"),
                "type": item.get("type"),
                "importance_score": item.get("importance_score", 0.0),
            }
            for item in sorted(
                entities,
                key=lambda entity: entity.get("importance_score", 0.0),
                reverse=True,
            )[:10]
        ],
    }


async def get_project_entities(
    db: AsyncSession,
    project_id: uuid.UUID,
    filters: dict | None = None,
) -> list[dict[str, Any]]:
    graph_names = await _load_project_graph_names(db, project_id)
    entities = await asyncio.to_thread(get_entities, graph_names, filters)
    for item in entities:
        item["canonical_entity_id"] = _stable_entity_id(str(item.get("name", "")))
    return entities


async def get_project_relations(
    db: AsyncSession,
    project_id: uuid.UUID,
    filters: dict | None = None,
) -> list[dict[str, Any]]:
    graph_names = await _load_project_graph_names(db, project_id)
    return await asyncio.to_thread(get_relations, graph_names, filters)


async def get_source_chunks(
    db: AsyncSession,
    project_id: uuid.UUID,
    entity_ids: list[str] | None = None,
    chunk_ids: list[str] | None = None,
) -> list[dict[str, Any]]:
    graph_documents = await _load_project_graph_documents(db, project_id)
    graph_names = [item["graph_name"] for item in graph_documents]
    raw_chunks = await asyncio.to_thread(get_chunks, graph_names)
    raw_entities = await asyncio.to_thread(get_entities, graph_names)
    graph_to_document = {item["graph_name"]: item for item in graph_documents}

    selected_chunk_ids = set(chunk_ids or [])
    if entity_ids:
        for entity in raw_entities:
            entity_id = _stable_entity_id(str(entity.get("name", "")))
            if entity_id in set(entity_ids or []):
                document = graph_to_document.get(entity.get("graph"))
                if document is None:
                    continue
                for raw_chunk_id in entity.get("chunk_ids") or []:
                    selected_chunk_ids.add(
                        _stable_chunk_id(str(document["document_id"]), str(raw_chunk_id))
                    )

    results: list[dict[str, Any]] = []
    for item in raw_chunks:
        document = graph_to_document.get(item.get("graph"))
        if document is None:
            continue
        canonical_chunk_id = _stable_chunk_id(
            str(document["document_id"]),
            str(item.get("chunk_id", "")),
        )
        if selected_chunk_ids and canonical_chunk_id not in selected_chunk_ids:
            continue
        results.append(
            {
                "chunk_id": canonical_chunk_id,
                "raw_chunk_id": item.get("chunk_id"),
                "document_id": str(document["document_id"]),
                "document_title": document["title"],
                "page": item.get("page"),
                "chapter_id": item.get("chapter_id"),
                "section_id": item.get("section_id"),
                "text": item.get("text", ""),
                "graph": item.get("graph"),
            }
        )
    return results


async def ask_graph_semantically(
    db: AsyncSession,
    project_id: uuid.UUID,
    question: str,
) -> dict[str, Any]:
    graph_names = await _load_project_graph_names(db, project_id)
    answer = await query_kg(graph_names, question)
    return {
        "project_id": str(project_id),
        "question": question,
        "answer": answer,
        "graph_count": len(graph_names),
    }


async def get_project_image_evidence(
    db: AsyncSession,
    project_id: uuid.UUID,
    entity_names: list[str],
) -> list[dict[str, Any]]:
    graph_names = await _load_project_graph_names(db, project_id)
    return await asyncio.to_thread(get_image_evidence, graph_names, entity_names)


async def get_material_canonical_state(
    db: AsyncSession,
    material_id: uuid.UUID,
) -> dict[str, Any] | None:
    state = await load_material_canonical_state(db, material_id)
    if state is None:
        return None
    return {
        "material_id": str(state.material_id),
        "ckb_id": state.ckb_id,
        "package_id": state.package_id,
        "blueprint_id": state.blueprint_id,
        "package_version": state.package_version,
        "review_state": state.review_state,
        "course_config_json": state.course_config_json,
        "blueprint_json": state.blueprint_json,
        "package_json": state.package_json,
    }


async def get_module_projection(
    db: AsyncSession,
    material_id: uuid.UUID,
    module_id: uuid.UUID,
) -> dict[str, Any]:
    return await runtime_get_module_projection(db, material_id, module_id)


async def get_section_projection(
    db: AsyncSession,
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    locator: str,
) -> dict[str, Any]:
    return await runtime_get_section_projection(db, material_id, module_id, locator)


async def apply_course_edit(
    db: AsyncSession,
    material_id: uuid.UUID,
    operation_type: str,
    params: dict[str, Any] | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    return await runtime_apply_material_course_edit(
        db=db,
        material_id=material_id,
        operation_type=operation_type,
        params=params,
        reason=reason,
        actor="langchain_tool",
    )


async def split_material_module(
    db: AsyncSession,
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    split_after_beat_idx: int,
    reason: str | None = None,
) -> dict[str, Any]:
    return await runtime_apply_material_course_edit(
        db=db,
        material_id=material_id,
        operation_type="split_module",
        params={
            "module_id": str(module_id),
            "split_after_beat_idx": int(split_after_beat_idx),
        },
        reason=reason,
        actor="langchain_tool",
    )


async def rename_material_module(
    db: AsyncSession,
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    title: str,
    reason: str | None = None,
) -> dict[str, Any]:
    return await runtime_apply_material_course_edit(
        db=db,
        material_id=material_id,
        operation_type="rename_module",
        params={
            "module_id": str(module_id),
            "new_title": title.strip(),
        },
        reason=reason,
        actor="langchain_tool",
    )


async def merge_material_modules(
    db: AsyncSession,
    material_id: uuid.UUID,
    module_ids: list[uuid.UUID],
    reason: str | None = None,
) -> dict[str, Any]:
    return await runtime_apply_material_course_edit(
        db=db,
        material_id=material_id,
        operation_type="merge_modules",
        params={"module_ids": [str(module_id) for module_id in module_ids]},
        reason=reason,
        actor="langchain_tool",
    )


async def set_material_module_bloom_target(
    db: AsyncSession,
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    bloom_level: str,
    reason: str | None = None,
) -> dict[str, Any]:
    return await runtime_apply_material_course_edit(
        db=db,
        material_id=material_id,
        operation_type="set_module_bloom_target",
        params={
            "module_id": str(module_id),
            "bloom_level": bloom_level,
        },
        reason=reason,
        actor="langchain_tool",
    )


async def get_material_beat_image_candidates(
    db: AsyncSession,
    material_id: uuid.UUID,
    beat_id: str,
) -> dict[str, Any]:
    return await runtime_get_material_beat_image_candidates(
        db=db,
        material_id=material_id,
        beat_id=beat_id,
    )


async def replace_material_beat_visual_asset(
    db: AsyncSession,
    material_id: uuid.UUID,
    beat_id: str,
    document_image_asset_id: str,
    *,
    caption: str | None = None,
    alt_text: str | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    return await runtime_apply_material_course_edit(
        db=db,
        material_id=material_id,
        operation_type="replace_beat_visual_asset",
        params={
            "beat_id": beat_id,
            "document_image_asset_id": document_image_asset_id,
            "caption": caption,
            "alt_text": alt_text,
        },
        reason=reason,
        actor="langchain_tool",
    )


async def suppress_material_beat_visual_asset(
    db: AsyncSession,
    material_id: uuid.UUID,
    beat_id: str,
    reason: str | None = None,
) -> dict[str, Any]:
    return await runtime_apply_material_course_edit(
        db=db,
        material_id=material_id,
        operation_type="suppress_beat_visual_asset",
        params={"beat_id": beat_id},
        reason=reason,
        actor="langchain_tool",
    )


async def enable_auto_material_beat_visual_asset(
    db: AsyncSession,
    material_id: uuid.UUID,
    beat_id: str,
    reason: str | None = None,
) -> dict[str, Any]:
    return await runtime_apply_material_course_edit(
        db=db,
        material_id=material_id,
        operation_type="enable_auto_beat_visual_asset",
        params={"beat_id": beat_id},
        reason=reason,
        actor="langchain_tool",
    )


async def regenerate_material_module(
    db: AsyncSession,
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    instructions: str,
    *,
    regeneration_scope: str = "full_module",
    target_beat_indices: list[int] | None = None,
    rewrite_mode: str = "refine",
    preserve: list[str] | None = None,
    target_bloom_level: str | None = None,
    retrieval_scope: str = "module_only",
    reason: str | None = None,
) -> dict[str, Any]:
    return await runtime_apply_material_course_edit(
        db=db,
        material_id=material_id,
        operation_type="regenerate_module",
        params={
            "module_id": str(module_id),
            "instructions": instructions,
            "regeneration_scope": regeneration_scope,
            "target_beat_indices": target_beat_indices,
            "rewrite_mode": rewrite_mode,
            "preserve": preserve or [],
            "target_bloom_level": target_bloom_level,
            "retrieval_scope": retrieval_scope,
            "reason": reason,
        },
        reason=reason,
        actor="langchain_tool",
    )


async def apply_presentation_patch(
    db: AsyncSession,
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    patch_ops: list[dict[str, Any]],
    reason: str | None = None,
) -> dict[str, Any]:
    return await runtime_apply_presentation_patch(
        db=db,
        material_id=material_id,
        module_id=module_id,
        patch_ops=patch_ops,
        reason=reason,
        actor="langchain_tool",
    )


async def replace_module_notes(
    db: AsyncSession,
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    notes_md: str | None,
    reason: str | None = None,
) -> dict[str, Any]:
    return await runtime_replace_module_projection_notes(
        db=db,
        material_id=material_id,
        module_id=module_id,
        notes_md=notes_md,
        reason=reason,
        actor="langchain_tool",
    )


async def replace_module_speaker_notes(
    db: AsyncSession,
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    speaker_notes_md: str | None,
    reason: str | None = None,
) -> dict[str, Any]:
    return await runtime_replace_module_projection_speaker_notes(
        db=db,
        material_id=material_id,
        module_id=module_id,
        speaker_notes_md=speaker_notes_md,
        reason=reason,
        actor="langchain_tool",
    )


async def _load_project_graph_names(db: AsyncSession, project_id: uuid.UUID) -> list[str]:
    return [item["graph_name"] for item in await _load_project_graph_documents(db, project_id)]


async def _load_project_graph_documents(
    db: AsyncSession,
    project_id: uuid.UUID,
) -> list[dict[str, Any]]:
    result = await db.execute(
        select(Document)
        .join(ProjectDocument, Document.id == ProjectDocument.document_id)
        .where(
            ProjectDocument.project_id == project_id,
            Document.status == DocumentStatus.READY.value,
        )
        .order_by(Document.processed_at.desc(), Document.uploaded_at.desc())
    )
    documents: list[dict[str, Any]] = []
    for document in result.scalars().all():
        documents.append(
            {
                "document_id": document.id,
                "title": document.original_filename or document.filename,
                "filename": document.filename,
                "language": document.detected_language or "it",
                "graph_name": document.falkordb_graph_id or f"kg_{document.id}",
            }
        )
    return documents
