"""Tests for chat session and message endpoints."""

import uuid

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.config import Settings
from backend.dependencies import get_current_user, get_db
from backend.models.chat import ChatSession, ChatMessage


class TestGetSession:
    async def test_get_existing_session(self, client, db, test_user, test_project):
        session = ChatSession(
            project_id=test_project.id,
            user_id=test_user.id,
            session_type="general",
        )
        db.add(session)
        await db.commit()
        await db.refresh(session)

        resp = await client.get(f"/api/v1/chat/sessions/{session.id}")
        assert resp.status_code == 200
        body = resp.json()
        assert body["session_type"] == "general"
        assert body["message_count"] == 0

    async def test_get_nonexistent_session(self, client):
        resp = await client.get(f"/api/v1/chat/sessions/{uuid.uuid4()}")
        assert resp.status_code == 404


class TestDeleteSession:
    async def test_delete_session(self, client, db, test_user, test_project):
        session = ChatSession(
            project_id=test_project.id,
            user_id=test_user.id,
        )
        db.add(session)
        await db.commit()
        await db.refresh(session)

        resp = await client.delete(f"/api/v1/chat/sessions/{session.id}")
        assert resp.status_code == 204


class TestListMessages:
    async def test_empty_messages(self, client, db, test_user, test_project):
        session = ChatSession(
            project_id=test_project.id,
            user_id=test_user.id,
        )
        db.add(session)
        await db.commit()
        await db.refresh(session)

        resp = await client.get(f"/api/v1/chat/sessions/{session.id}/messages")
        assert resp.status_code == 200
        assert resp.json() == []

    async def test_list_messages_returns_chronological(
        self, client, db, test_user, test_project
    ):
        session = ChatSession(
            project_id=test_project.id,
            user_id=test_user.id,
        )
        db.add(session)
        await db.flush()

        msg1 = ChatMessage(
            session_id=session.id, role="user", content="Hello",
        )
        msg2 = ChatMessage(
            session_id=session.id, role="assistant", content="Hi there!",
        )
        db.add_all([msg1, msg2])
        await db.commit()
        await db.refresh(session)

        resp = await client.get(f"/api/v1/chat/sessions/{session.id}/messages")
        assert resp.status_code == 200
        messages = resp.json()
        assert len(messages) == 2
        assert messages[0]["role"] == "user"
        assert messages[1]["role"] == "assistant"


class TestConfigState:
    async def test_config_state_general_session_rejected(
        self, client, db, test_user, test_project
    ):
        session = ChatSession(
            project_id=test_project.id,
            user_id=test_user.id,
            session_type="general",
        )
        db.add(session)
        await db.commit()
        await db.refresh(session)

        resp = await client.get(f"/api/v1/chat/sessions/{session.id}/config")
        assert resp.status_code == 400

    async def test_config_state_configuration_session(
        self, client, db, test_user, test_project
    ):
        session = ChatSession(
            project_id=test_project.id,
            user_id=test_user.id,
            session_type="configuration",
            config_state={"material_type": "course", "collected": {}},
        )
        db.add(session)
        await db.commit()
        await db.refresh(session)

        resp = await client.get(f"/api/v1/chat/sessions/{session.id}/config")
        assert resp.status_code == 200
        body = resp.json()
        assert body["material_type"] == "course"


class TestSendMessage:
    async def test_configuration_message_persists_config_state(
        self, client, db, test_user, test_project, monkeypatch
    ):
        import backend.services.chat as chat_service

        session = ChatSession(
            project_id=test_project.id,
            user_id=test_user.id,
            session_type="configuration",
        )
        db.add(session)
        await db.commit()
        await db.refresh(session)

        config_payload = (
            '<config_proposal>'
            '{"material_type":"course","title":"Generated Course","target_audience":"Developers",'
            '"total_duration_minutes":60,"module_count":3}'
            '</config_proposal>'
        )

        async def fake_stream_llm_response(*args, **kwargs):
            yield "Ti propongo questa configurazione."
            yield config_payload

        class FakeTitleResponse:
            def raise_for_status(self):
                return None

            def json(self):
                return {"choices": [{"message": {"content": "Titolo Test"}}]}

        class FakeAsyncClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def post(self, *args, **kwargs):
                return FakeTitleResponse()

        monkeypatch.setattr(chat_service, "stream_llm_response", fake_stream_llm_response)
        monkeypatch.setattr(chat_service.httpx, "AsyncClient", FakeAsyncClient)

        resp = await client.post(
            f"/api/v1/chat/sessions/{session.id}/messages",
            json={"content": "Crea un corso"},
        )
        assert resp.status_code == 200
        await resp.aread()

        await db.refresh(session)
        await db.refresh(test_project)

        assert session.config_status == "ready"
        assert session.config_state["current_config"]["title"] == "Generated Course"
        assert test_project.title == "Titolo Test"


class TestApproveConfig:
    async def test_approve_not_configuration_session(
        self, client, db, test_user, test_project
    ):
        session = ChatSession(
            project_id=test_project.id,
            user_id=test_user.id,
            session_type="general",
        )
        db.add(session)
        await db.commit()
        await db.refresh(session)

        resp = await client.post(
            f"/api/v1/chat/sessions/{session.id}/config/approve"
        )
        assert resp.status_code == 400

    async def test_approve_no_config_collected(
        self, client, db, test_user, test_project
    ):
        session = ChatSession(
            project_id=test_project.id,
            user_id=test_user.id,
            session_type="configuration",
            config_status="ready",
            config_state={},
        )
        db.add(session)
        await db.commit()
        await db.refresh(session)

        resp = await client.post(
            f"/api/v1/chat/sessions/{session.id}/config/approve"
        )
        assert resp.status_code == 400

    async def test_approve_creates_material(
        self, client, db, test_user, test_project
    ):
        session = ChatSession(
            project_id=test_project.id,
            user_id=test_user.id,
            session_type="configuration",
            config_status="ready",
            config_state={
                "material_type": "course",
                "current_config": {
                    "material_type": "course",
                    "title": "Generated Course",
                    "objectives": "Learn X",
                },
            },
        )
        db.add(session)
        await db.commit()
        await db.refresh(session)

        resp = await client.post(
            f"/api/v1/chat/sessions/{session.id}/config/approve"
        )
        assert resp.status_code == 202
        body = resp.json()
        assert "material_id" in body
        assert body["status"] == "pending"

    async def test_approve_recovers_config_from_latest_proposal_message(
        self, client, db, test_user, test_project
    ):
        proposed_config = {
            "material_type": "course",
            "title": "Recovered Course",
            "target_audience": "Developers",
            "total_duration_minutes": 60,
            "module_count": 3,
        }

        session = ChatSession(
            project_id=test_project.id,
            user_id=test_user.id,
            session_type="configuration",
            config_status=None,
            config_state=None,
        )
        db.add(session)
        await db.flush()

        db.add(
            ChatMessage(
                session_id=session.id,
                role="assistant",
                content=(
                    "Configurazione proposta\n"
                    "<config_proposal>"
                    '{"material_type":"course","title":"Recovered Course","target_audience":"Developers",'
                    '"total_duration_minutes":60,"module_count":3}'
                    "</config_proposal>"
                ),
                message_type="config_proposal",
                metadata_={"proposed_config": proposed_config},
            )
        )
        await db.commit()
        await db.refresh(session)

        resp = await client.post(
            f"/api/v1/chat/sessions/{session.id}/config/approve"
        )
        assert resp.status_code == 202

        await db.refresh(session)
        assert session.config_status == "approved"
        assert session.config_state["current_config"]["title"] == "Recovered Course"

    async def test_bootstrapped_configuration_session_can_be_approved(
        self, db
    ):
        from backend.routers import chat
        from backend.services.dev_bootstrap import ensure_local_public_runtime_context

        settings = Settings(_env_file=None, local_public_runtime=True)
        context = await ensure_local_public_runtime_context(db, settings)
        session = context["configuration_session"]
        session.config_status = "ready"
        session.config_state = {
            "material_type": "course",
            "current_config": {
                "material_type": "course",
                "title": "Bootstrapped Course",
                "objectives": "Learn the public flow",
            },
        }
        await db.commit()
        await db.refresh(session)

        app = FastAPI()
        app.include_router(chat.router)

        async def _get_db():
            yield db

        async def _get_user():
            return context["user"]

        app.dependency_overrides[get_db] = _get_db
        app.dependency_overrides[get_current_user] = _get_user

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            resp = await client.post(
                f"/api/v1/chat/sessions/{session.id}/config/approve"
            )

        assert resp.status_code == 202
        body = resp.json()
        assert body["status"] == "pending"

        await db.refresh(session)
        assert session.config_status == "approved"
