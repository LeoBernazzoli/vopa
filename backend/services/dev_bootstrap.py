"""Bootstrap helpers for the local public runtime profile."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import Settings
from backend.models.chat import ChatSession
from backend.models.enums import SessionType
from backend.models.project import Project
from backend.models.user import User


async def ensure_local_public_runtime_user(
    db: AsyncSession,
    settings: Settings,
) -> User:
    stmt = select(User).where(
        User.zitadel_user_id == settings.local_public_dev_user_external_id
    )
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()
    if user is not None:
        return user

    user = User(
        zitadel_user_id=settings.local_public_dev_user_external_id,
        zitadel_org_id=settings.local_public_dev_org_id,
        email=settings.local_public_dev_email,
        name=settings.local_public_dev_name,
        surname=settings.local_public_dev_surname,
        role="user",
        is_active=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def ensure_local_public_runtime_project(
    db: AsyncSession,
    user: User,
    settings: Settings,
) -> Project:
    stmt = select(Project).where(
        Project.user_id == user.id,
        Project.title == settings.local_public_dev_project_title,
    )
    result = await db.execute(stmt)
    project = result.scalar_one_or_none()
    if project is not None:
        return project

    project = Project(
        user_id=user.id,
        org_id=user.zitadel_org_id,
        title=settings.local_public_dev_project_title,
        description="Synthetic project for the portfolio local public runtime.",
    )
    db.add(project)
    await db.commit()
    await db.refresh(project)
    return project


async def ensure_local_public_runtime_config_session(
    db: AsyncSession,
    user: User,
    project: Project,
    settings: Settings,
) -> ChatSession:
    stmt = (
        select(ChatSession)
        .where(
            ChatSession.project_id == project.id,
            ChatSession.user_id == user.id,
            ChatSession.session_type == SessionType.CONFIGURATION.value,
            ChatSession.title == settings.local_public_dev_config_session_name,
        )
        .order_by(ChatSession.created_at.asc())
    )
    result = await db.execute(stmt)
    session = result.scalars().first()
    if session is not None:
        return session

    session = ChatSession(
        project_id=project.id,
        user_id=user.id,
        title=settings.local_public_dev_config_session_name,
        session_type=SessionType.CONFIGURATION.value,
        config_state={
            "material_type": None,
            "collected": {},
            "pending_questions": [],
            "current_config": {},
        },
        config_status=None,
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return session


async def ensure_local_public_runtime_context(
    db: AsyncSession,
    settings: Settings,
) -> dict[str, object]:
    user = await ensure_local_public_runtime_user(db, settings)
    project = await ensure_local_public_runtime_project(db, user, settings)
    configuration_session = await ensure_local_public_runtime_config_session(
        db, user, project, settings
    )
    return {
        "user": user,
        "project": project,
        "configuration_session": configuration_session,
    }
