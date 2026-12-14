"""Document CRUD, upload, and knowledge graph endpoints."""

import asyncio
import uuid

from arq.connections import ArqRedis, create_pool
from fastapi import APIRouter, HTTPException, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from backend.config import get_settings
from backend.dependencies import DB, CurrentUser, MinIO
from backend.models.document import Document
from backend.schemas.document import (
    DocumentRead,
    DocumentUploadResponse,
    EntityRead,
    GraphData,
    KnowledgeSummary,
    RelationRead,
)
from backend.services import storage as storage_svc
from backend.services.falkordb import (
    _get_client as fdb_get_client,
)
from backend.services.falkordb import (
    get_entities as fdb_get_entities,
)
from backend.services.falkordb import (
    get_relations as fdb_get_relations,
)
from backend.worker import _redis_settings_from_url

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])

ALLOWED_MIME_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "text/markdown",
    "text/html",
}
MAX_FILE_SIZE = 100 * 1024 * 1024  # 100 MB


@router.get("", response_model=list[DocumentRead])
async def list_documents(
    user: CurrentUser,
    db: DB,
    doc_status: str | None = Query(None, alias="status"),
):
    stmt = select(Document).where(Document.user_id == user.id)
    if doc_status:
        stmt = stmt.where(Document.status == doc_status)
    stmt = stmt.order_by(Document.uploaded_at.desc())
    result = await db.execute(stmt)
    return result.scalars().all()


@router.post("", response_model=DocumentUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile,
    user: CurrentUser,
    db: DB,
    minio: MinIO,
    pipeline_version: str = Query("15.3", alias="pipeline_version"),
):
    if file.content_type not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported file type: {file.content_type}",
        )

    file_data = await file.read()
    if len(file_data) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="File exceeds 100 MB limit",
        )

    storage_path = await storage_svc.upload_document(
        client=minio,
        file_data=file_data,
        filename=file.filename or "unnamed",
        content_type=file.content_type or "application/octet-stream",
        user_id=user.id,
    )

    doc = Document(
        user_id=user.id,
        org_id=user.zitadel_org_id,
        filename=file.filename or "unnamed",
        original_filename=file.filename or "unnamed",
        mime_type=file.content_type or "application/octet-stream",
        size_bytes=len(file_data),
        minio_path=storage_path,
        pipeline_version=pipeline_version,
    )
    db.add(doc)
    await db.commit()
    await db.refresh(doc)

    # Enqueue ARQ job for pipeline processing
    settings = get_settings()
    pool: ArqRedis = await create_pool(
        _redis_settings_from_url(settings.arq_redis_url)
    )
    job = await pool.enqueue_job("process_document", str(doc.id), pipeline_version)
    await pool.aclose()

    return DocumentUploadResponse(
        document_id=doc.id,
        job_id=job.job_id,
        status=doc.status,
        pipeline_version=pipeline_version,
    )


@router.get("/{document_id}", response_model=DocumentRead)
async def get_document(document_id: uuid.UUID, user: CurrentUser, db: DB):
    doc = await _get_user_document(db, document_id, user.id)
    return doc


@router.get("/{document_id}/download")
async def get_document_download_url(
    document_id: uuid.UUID, user: CurrentUser, db: DB, minio: MinIO
):
    """Return a presigned MinIO URL for document preview/download (1h expiry)."""
    doc = await _get_user_document(db, document_id, user.id)
    url = await storage_svc.get_document_url(minio, doc.minio_path)
    return {
        "url": url,
        "filename": doc.original_filename or doc.filename,
        "mime_type": doc.mime_type,
    }


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: uuid.UUID, user: CurrentUser, db: DB, minio: MinIO
):
    doc = await _get_user_document(db, document_id, user.id)
    # Delete from MinIO
    from backend.config import get_settings
    settings = get_settings()
    await storage_svc.delete_file(minio, settings.minio_documents_bucket, doc.minio_path)
    # TODO: Delete KG from FalkorDB
    await db.delete(doc)
    await db.commit()


@router.post("/{document_id}/reprocess", status_code=status.HTTP_202_ACCEPTED)
async def reprocess_document(document_id: uuid.UUID, user: CurrentUser, db: DB):
    doc = await _get_user_document(db, document_id, user.id)
    doc.status = "uploaded"
    doc.error_message = None
    await db.commit()

    settings = get_settings()
    pool: ArqRedis = await create_pool(
        _redis_settings_from_url(settings.arq_redis_url)
    )
    requested_pipeline = doc.pipeline_version or "15.3"
    job = await pool.enqueue_job("process_document", str(doc.id), requested_pipeline)
    await pool.aclose()

    return {"job_id": job.job_id, "status": "queued", "pipeline_version": requested_pipeline}


@router.get("/{document_id}/progress")
async def document_progress(document_id: uuid.UUID, user: CurrentUser, db: DB):
    """SSE stream for document processing progress via Redis Pub/Sub."""
    _ = await _get_user_document(db, document_id, user.id)

    from backend.services.sse import DOCUMENT_PROGRESS_CHANNEL, subscribe_progress

    return StreamingResponse(
        subscribe_progress(DOCUMENT_PROGRESS_CHANNEL, document_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ----- Knowledge Graph sub-endpoints -----

@router.get("/{document_id}/knowledge", response_model=KnowledgeSummary)
async def knowledge_summary(document_id: uuid.UUID, user: CurrentUser, db: DB):
    doc = await _get_user_document(db, document_id, user.id)
    # TODO: Query FalkorDB for entity/relation counts and chapters
    return KnowledgeSummary(
        entity_count=doc.entity_count,
        relation_count=doc.relation_count,
        chapters=[],
        classification=doc.classification,
    )


@router.get("/{document_id}/knowledge/entities", response_model=list[EntityRead])
async def knowledge_entities(document_id: uuid.UUID, user: CurrentUser, db: DB):
    _ = await _get_user_document(db, document_id, user.id)
    graph_name = f"kg_{document_id}"
    raw = await asyncio.to_thread(fdb_get_entities, [graph_name])
    return [
        EntityRead(
            id=e["name"],
            name=e["name"],
            entity_type=e.get("type", "unknown"),
            properties={
                k: v for k, v in e.items()
                if k not in ("name", "type", "graph") and v
            },
        )
        for e in raw
    ]


@router.get("/{document_id}/knowledge/relations", response_model=list[RelationRead])
async def knowledge_relations(document_id: uuid.UUID, user: CurrentUser, db: DB):
    _ = await _get_user_document(db, document_id, user.id)
    graph_name = f"kg_{document_id}"
    raw = await asyncio.to_thread(fdb_get_relations, [graph_name])
    return [
        RelationRead(
            source_id=r["source"],
            target_id=r["target"],
            relation_type=r.get("type", "relates_to"),
            properties={
                k: v for k, v in r.items()
                if k not in ("source", "target", "type", "graph") and v
            },
        )
        for r in raw
    ]


@router.get("/{document_id}/knowledge/chapters")
async def knowledge_chapters(document_id: uuid.UUID, user: CurrentUser, db: DB):
    _ = await _get_user_document(db, document_id, user.id)
    graph_name = f"kg_{document_id}"
    client = fdb_get_client()
    graph = client.select_graph(graph_name)
    try:
        result = await asyncio.to_thread(
            lambda: graph.query(
                "MATCH (c:Chunk) WHERE c.chapter_id <> '' RETURN DISTINCT c.chapter_id, count(c) ORDER BY c.chapter_id"
            ).result_set
        )
        return [{"chapter_id": row[0], "chunk_count": row[1]} for row in result]
    except Exception:
        return []


@router.get("/{document_id}/knowledge/graph", response_model=GraphData)
async def knowledge_graph(document_id: uuid.UUID, user: CurrentUser, db: DB):
    _ = await _get_user_document(db, document_id, user.id)
    graph_name = f"kg_{document_id}"
    entities, relations = await asyncio.gather(
        asyncio.to_thread(fdb_get_entities, [graph_name]),
        asyncio.to_thread(fdb_get_relations, [graph_name]),
    )
    nodes = [
        {"id": e["name"], "label": e["name"], "type": e.get("type", "unknown")}
        for e in entities
    ]
    edges = [
        {"source": r["source"], "target": r["target"], "label": r.get("type", "")}
        for r in relations
    ]
    return GraphData(nodes=nodes, edges=edges)


@router.get("/{document_id}/knowledge/images")
async def knowledge_images(document_id: uuid.UUID, user: CurrentUser, db: DB):
    _ = await _get_user_document(db, document_id, user.id)
    graph_name = f"kg_{document_id}"
    client = fdb_get_client()
    graph = client.select_graph(graph_name)
    try:
        result = await asyncio.to_thread(
            lambda: graph.query("MATCH (i:Image) RETURN i").result_set
        )
        return [
            {
                "description": row[0].properties.get("description", ""),
                "page": row[0].properties.get("page", 0),
                "storage_path": row[0].properties.get("storage_path", ""),
            }
            for row in result
        ]
    except Exception:
        return []


@router.get("/{document_id}/knowledge/search")
async def knowledge_search(
    document_id: uuid.UUID,
    q: str,
    user: CurrentUser,
    db: DB,
):
    _ = await _get_user_document(db, document_id, user.id)
    graph_name = f"kg_{document_id}"
    raw = await asyncio.to_thread(
        fdb_get_entities, [graph_name], {"name_contains": q}
    )
    return [
        {
            "name": e["name"],
            "type": e.get("type", "unknown"),
            "definition": e.get("definition", ""),
        }
        for e in raw
    ]


# ----- Helpers -----

async def _get_user_document(
    db, document_id: uuid.UUID, user_id: uuid.UUID
) -> Document:
    stmt = select(Document).where(
        Document.id == document_id, Document.user_id == user_id
    )
    result = await db.execute(stmt)
    doc = result.scalar_one_or_none()
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    return doc
