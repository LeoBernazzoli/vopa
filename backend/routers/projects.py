"""Project CRUD and document association endpoints."""

import uuid

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import selectinload

from backend.dependencies import CurrentUser, DB
from backend.schemas.material import MaterialRead
from backend.schemas.project import (
    ProjectCreate,
    ProjectDocumentsAdd,
    ProjectRead,
    ProjectUpdate,
)

router = APIRouter(prefix="/api/v1/projects", tags=["projects"])


@router.get("", response_model=list[ProjectRead])
async def list_projects(user: CurrentUser, db: DB):
    from backend.models.project import Project
    stmt = (
        select(Project)
        .where(Project.user_id == user.id)
        .order_by(Project.updated_at.desc())
    )
    result = await db.execute(stmt)
    return result.scalars().all()


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
async def create_project(body: ProjectCreate, user: CurrentUser, db: DB):
    from backend.models.project import Project
    project = Project(
        user_id=user.id,
        org_id=user.zitadel_org_id,
        title=body.title,
        description=body.description,
    )
    db.add(project)
    await db.commit()
    await db.refresh(project)
    return project


@router.get("/{project_id}", response_model=ProjectRead)
async def get_project(project_id: uuid.UUID, user: CurrentUser, db: DB):
    project = await _get_user_project(db, project_id, user.id)
    return project


@router.put("/{project_id}", response_model=ProjectRead)
async def update_project(
    project_id: uuid.UUID, body: ProjectUpdate, user: CurrentUser, db: DB
):
    project = await _get_user_project(db, project_id, user.id)
    update_data = body.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(project, key, value)
    await db.commit()
    await db.refresh(project)
    return project


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(project_id: uuid.UUID, user: CurrentUser, db: DB):
    project = await _get_user_project(db, project_id, user.id)
    await db.delete(project)
    await db.commit()


# ----- Project documents -----

@router.get("/{project_id}/documents")
async def list_project_documents(
    project_id: uuid.UUID, user: CurrentUser, db: DB
):
    project = await _get_user_project(db, project_id, user.id)
    from backend.models.document import Document
    from backend.models.project import ProjectDocument
    stmt = (
        select(Document)
        .join(ProjectDocument, Document.id == ProjectDocument.document_id)
        .where(ProjectDocument.project_id == project_id)
    )
    result = await db.execute(stmt)
    return result.scalars().all()


@router.post("/{project_id}/documents", status_code=status.HTTP_204_NO_CONTENT)
async def add_documents_to_project(
    project_id: uuid.UUID,
    body: ProjectDocumentsAdd,
    user: CurrentUser,
    db: DB,
):
    project = await _get_user_project(db, project_id, user.id)
    from backend.models.document import Document
    from backend.models.project import ProjectDocument

    requested_doc_ids = list(dict.fromkeys(body.document_ids))
    if not requested_doc_ids:
        return

    owned_docs_stmt = select(Document.id).where(
        Document.user_id == user.id,
        Document.id.in_(requested_doc_ids),
    )
    owned_docs_result = await db.execute(owned_docs_stmt)
    owned_doc_ids = {row[0] for row in owned_docs_result.all()}

    missing_doc_ids = [
        str(doc_id) for doc_id in requested_doc_ids if doc_id not in owned_doc_ids
    ]
    if missing_doc_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"missing_document_ids": missing_doc_ids},
        )

    existing_links_stmt = select(ProjectDocument.document_id).where(
        ProjectDocument.project_id == project_id,
        ProjectDocument.document_id.in_(requested_doc_ids),
    )
    existing_links_result = await db.execute(existing_links_stmt)
    existing_doc_ids = {row[0] for row in existing_links_result.all()}

    new_doc_ids = [
        doc_id for doc_id in requested_doc_ids if doc_id not in existing_doc_ids
    ]
    for doc_id in new_doc_ids:
        pd = ProjectDocument(project_id=project_id, document_id=doc_id)
        db.add(pd)

    # Keep the count stable even if the client retries an already linked document.
    project.document_count = (project.document_count or 0) + len(new_doc_ids)
    await db.commit()


@router.delete(
    "/{project_id}/documents/{doc_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def remove_document_from_project(
    project_id: uuid.UUID, doc_id: uuid.UUID, user: CurrentUser, db: DB
):
    project = await _get_user_project(db, project_id, user.id)
    from backend.models.project import ProjectDocument
    stmt = delete(ProjectDocument).where(
        ProjectDocument.project_id == project_id,
        ProjectDocument.document_id == doc_id,
    )
    await db.execute(stmt)
    project.document_count = max(0, project.document_count - 1)
    await db.commit()


# ----- Project knowledge (cross-document) -----

@router.get("/{project_id}/knowledge")
async def project_knowledge(project_id: uuid.UUID, user: CurrentUser, db: DB):
    _ = await _get_user_project(db, project_id, user.id)
    # TODO: Query FalkorDB for unified KG across project documents
    return {"entities": [], "relations": []}


@router.get("/{project_id}/knowledge/graph")
async def project_knowledge_graph(project_id: uuid.UUID, user: CurrentUser, db: DB):
    _ = await _get_user_project(db, project_id, user.id)
    # TODO: Query FalkorDB for aggregated graph visualization
    return {"nodes": [], "edges": []}


@router.get("/{project_id}/knowledge/search")
async def project_knowledge_search(
    project_id: uuid.UUID, q: str, user: CurrentUser, db: DB
):
    _ = await _get_user_project(db, project_id, user.id)
    # TODO: Vector search cross-document in FalkorDB
    return []


# ----- Project materials -----

@router.get("/{project_id}/materials", response_model=list[MaterialRead])
async def list_project_materials(
    project_id: uuid.UUID,
    user: CurrentUser,
    db: DB,
    material_type: str | None = None,
    material_status: str | None = None,
):
    _ = await _get_user_project(db, project_id, user.id)
    from backend.models.material import Material
    stmt = select(Material).where(
        Material.project_id == project_id, Material.user_id == user.id
    )
    if material_type:
        stmt = stmt.where(Material.material_type == material_type)
    if material_status:
        stmt = stmt.where(Material.status == material_status)
    stmt = stmt.order_by(Material.updated_at.desc())
    result = await db.execute(stmt)
    return result.scalars().all()


# ----- Chat sessions for project -----

@router.get("/{project_id}/chat/sessions")
async def list_project_chat_sessions(
    project_id: uuid.UUID,
    user: CurrentUser,
    db: DB,
    session_type: str | None = None,
):
    _ = await _get_user_project(db, project_id, user.id)
    from backend.models.chat import ChatSession
    stmt = select(ChatSession).where(
        ChatSession.project_id == project_id, ChatSession.user_id == user.id
    )
    if session_type:
        stmt = stmt.where(ChatSession.session_type == session_type)
    stmt = stmt.order_by(ChatSession.created_at.desc())
    result = await db.execute(stmt)
    return result.scalars().all()


@router.post("/{project_id}/chat/sessions", status_code=status.HTTP_201_CREATED)
async def create_chat_session(
    project_id: uuid.UUID,
    body: dict,
    user: CurrentUser,
    db: DB,
):
    _ = await _get_user_project(db, project_id, user.id)
    from backend.models.chat import ChatSession
    session = ChatSession(
        project_id=project_id,
        user_id=user.id,
        session_type=body.get("session_type", "general"),
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return session


# ----- Helpers -----

async def _get_user_project(db, project_id: uuid.UUID, user_id: uuid.UUID):
    from backend.models.project import Project
    stmt = select(Project).where(
        Project.id == project_id, Project.user_id == user_id
    )
    result = await db.execute(stmt)
    project = result.scalar_one_or_none()
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Project not found"
        )
    return project
