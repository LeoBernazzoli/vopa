"""Chat session and message endpoints with SSE streaming."""

import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from backend.dependencies import CurrentUser, DB
from backend.models.chat import ChatMessage, ChatSession
from backend.models.material import Material
from backend.schemas.chat import (
    ChatMessageCreate,
    ChatMessageRead,
    ChatSessionRead,
    ConfigState,
)
from backend.services.chat import (
    compute_pending_fields,
    extract_config_updates,
    handle_message,
)

router = APIRouter(prefix="/api/v1/chat", tags=["chat"])


# ----- Chat session detail -----

@router.get("/sessions/{session_id}", response_model=ChatSessionRead)
async def get_session(session_id: uuid.UUID, user: CurrentUser, db: DB):
    session = await _get_user_session(db, session_id, user.id)
    return session


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(session_id: uuid.UUID, user: CurrentUser, db: DB):
    session = await _get_user_session(db, session_id, user.id)
    await db.delete(session)
    await db.commit()


# ----- Messages -----

@router.get("/sessions/{session_id}/messages", response_model=list[ChatMessageRead])
async def list_messages(session_id: uuid.UUID, user: CurrentUser, db: DB):
    """Return all messages in a session, ordered chronologically."""
    _ = await _get_user_session(db, session_id, user.id)
    stmt = (
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at.asc())
    )
    result = await db.execute(stmt)
    return result.scalars().all()


@router.post("/sessions/{session_id}/messages")
async def send_message(
    session_id: uuid.UUID,
    body: ChatMessageCreate,
    user: CurrentUser,
    db: DB,
):
    """Send a user message and stream the AI response via SSE.

    SSE frames:
      data: {"token": "..."} — each LLM token
      data: {"done": true, "message_type": "text|config_proposal|structure_proposal", "metadata": {...}}
    """
    session = await _get_user_session(db, session_id, user.id)

    # Save user message
    user_msg = ChatMessage(
        session_id=session_id,
        role="user",
        content=body.content,
    )
    db.add(user_msg)
    session.message_count = (session.message_count or 0) + 1
    session.last_message_at = datetime.now(timezone.utc)
    await db.commit()

    # Stream AI response
    async def event_stream():
        async for frame in handle_message(
            db, session, body.content,
            document_context=body.document_context,
            active_section=body.active_section,
        ):
            yield f"data: {frame}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ----- Configuration state (for configuration sessions) -----

@router.get("/sessions/{session_id}/config", response_model=ConfigState)
async def get_config_state(session_id: uuid.UUID, user: CurrentUser, db: DB):
    session = await _get_user_session(db, session_id, user.id)
    if session.session_type != "configuration":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Config state only available for configuration sessions",
        )
    return ConfigState(**(session.config_state or {}))


@router.post("/sessions/{session_id}/config/approve", status_code=status.HTTP_202_ACCEPTED)
async def approve_config(
    session_id: uuid.UUID, user: CurrentUser, db: DB, body: dict | None = None
):
    """Approve the collected configuration and create a material.

    Transitions config_status: ready → approved.
    Creates a Material with status "pending" and kicks off the pipeline.
    """
    session = await _get_user_session(db, session_id, user.id)

    if session.session_type != "configuration":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Can only approve config for configuration sessions",
        )
    if session.config_status not in (None, "ready"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Config status is '{session.config_status}', expected 'ready'",
        )

    config_state = session.config_state or {}
    current_config = config_state.get("current_config", {})

    if not current_config:
        recovered_state = await _recover_config_state_from_messages(db, session)
        if recovered_state is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No config collected yet",
            )
        config_state = recovered_state
        current_config = config_state["current_config"]
        session.config_state = config_state
        if not config_state.get("pending_questions"):
            session.config_status = "ready"

    material_type = (
        config_state.get("material_type")
        or current_config.get("material_type")
        or "course"
    )

    # Extract title with fallback for various naming conventions
    title = (
        current_config.get("title")
        or current_config.get("course_title")
        or current_config.get("quiz_title")
        or "Untitled"
    )

    # Extract selected document IDs from request body
    selected_doc_ids = None
    if body and body.get("document_ids"):
        selected_doc_ids = [uuid.UUID(d) for d in body["document_ids"]]

    # Create material
    material = Material(
        project_id=session.project_id,
        user_id=user.id,
        org_id=user.zitadel_org_id,
        material_type=material_type,
        title=title,
        config=current_config,
        status="pending",
        chat_session_id=session.id,
        source_document_ids=selected_doc_ids,
    )
    db.add(material)
    await db.flush()  # get material.id

    # Update session
    session.config_status = "approved"
    session.material_id = material.id

    # Add system message recording the approval
    approval_msg = ChatMessage(
        session_id=session.id,
        role="system",
        content=f"Configuration approved. Material created: {material.id}",
        message_type="generation_trigger",
        metadata_={"material_id": str(material.id), "config": current_config},
    )
    db.add(approval_msg)
    session.message_count = (session.message_count or 0) + 1
    await db.commit()
    await db.refresh(material)

    # TODO: Enqueue ARQ job for KG Quality Gate + Structure Builder
    job_id = f"pipeline-{material.id}"

    return {
        "material_id": str(material.id),
        "job_id": job_id,
        "status": "pending",
    }


# ----- Helpers -----

async def _get_user_session(db, session_id: uuid.UUID, user_id: uuid.UUID):
    stmt = select(ChatSession).where(
        ChatSession.id == session_id, ChatSession.user_id == user_id
    )
    result = await db.execute(stmt)
    session = result.scalar_one_or_none()
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Chat session not found"
        )
    return session


async def _recover_config_state_from_messages(
    db,
    session: ChatSession,
) -> dict | None:
    stmt = (
        select(ChatMessage)
        .where(
            ChatMessage.session_id == session.id,
            ChatMessage.role == "assistant",
            ChatMessage.message_type == "config_proposal",
        )
        .order_by(ChatMessage.created_at.desc())
    )
    result = await db.execute(stmt)
    proposal_msg = result.scalars().first()
    if proposal_msg is None:
        return None

    proposed_config = None
    if isinstance(proposal_msg.metadata_, dict):
        candidate = proposal_msg.metadata_.get("proposed_config")
        if isinstance(candidate, dict) and candidate:
            proposed_config = candidate

    if proposed_config is None:
        candidate = extract_config_updates(proposal_msg.content or "")
        if isinstance(candidate, dict) and candidate:
            proposed_config = candidate

    if proposed_config is None:
        return None

    repaired_state = dict(session.config_state or {})
    repaired_state["current_config"] = proposed_config

    material_type = (
        repaired_state.get("material_type")
        or proposed_config.get("material_type")
        or "course"
    )
    repaired_state["material_type"] = material_type

    collected = repaired_state.get("collected")
    if not isinstance(collected, dict):
        collected = {}
    for key, value in proposed_config.items():
        if key != "material_type" and value is not None:
            collected[key] = value
    repaired_state["collected"] = collected
    repaired_state["pending_questions"] = compute_pending_fields(repaired_state)

    return repaired_state
