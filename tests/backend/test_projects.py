"""Tests for project CRUD routes."""

import uuid

from sqlalchemy import select


class TestListProjects:
    async def test_empty_list(self, client):
        resp = await client.get("/api/v1/projects")
        assert resp.status_code == 200
        assert resp.json() == []

    async def test_list_returns_user_projects(self, client, test_project):
        resp = await client.get("/api/v1/projects")
        assert resp.status_code == 200
        projects = resp.json()
        assert len(projects) == 1
        assert projects[0]["title"] == "Test Project"


class TestCreateProject:
    async def test_create_minimal(self, client):
        resp = await client.post(
            "/api/v1/projects",
            json={"title": "New Project"},
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["title"] == "New Project"
        assert body["description"] is None
        assert body["document_count"] == 0

    async def test_create_with_description(self, client):
        resp = await client.post(
            "/api/v1/projects",
            json={"title": "My Project", "description": "With a description"},
        )
        assert resp.status_code == 201
        assert resp.json()["description"] == "With a description"


class TestGetProject:
    async def test_get_existing(self, client, test_project):
        resp = await client.get(f"/api/v1/projects/{test_project.id}")
        assert resp.status_code == 200
        assert resp.json()["id"] == str(test_project.id)

    async def test_get_nonexistent(self, client):
        resp = await client.get(f"/api/v1/projects/{uuid.uuid4()}")
        assert resp.status_code == 404


class TestUpdateProject:
    async def test_update_title(self, client, test_project):
        resp = await client.put(
            f"/api/v1/projects/{test_project.id}",
            json={"title": "Updated Title"},
        )
        assert resp.status_code == 200
        assert resp.json()["title"] == "Updated Title"

    async def test_partial_update(self, client, test_project):
        resp = await client.put(
            f"/api/v1/projects/{test_project.id}",
            json={"description": "New description"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["description"] == "New description"
        assert body["title"] == "Test Project"  # unchanged


class TestDeleteProject:
    async def test_delete_existing(self, client, test_project):
        resp = await client.delete(f"/api/v1/projects/{test_project.id}")
        assert resp.status_code == 204

        # Verify gone
        resp = await client.get(f"/api/v1/projects/{test_project.id}")
        assert resp.status_code == 404


class TestProjectDocuments:
    async def test_add_documents(self, client, test_project, test_document):
        resp = await client.post(
            f"/api/v1/projects/{test_project.id}/documents",
            json={"document_ids": [str(test_document.id)]},
        )
        assert resp.status_code == 204

    async def test_add_documents_is_idempotent(
        self, client, db, test_project, test_document
    ):
        from backend.models.project import ProjectDocument

        resp = await client.post(
            f"/api/v1/projects/{test_project.id}/documents",
            json={"document_ids": [str(test_document.id), str(test_document.id)]},
        )
        assert resp.status_code == 204

        resp = await client.post(
            f"/api/v1/projects/{test_project.id}/documents",
            json={"document_ids": [str(test_document.id)]},
        )
        assert resp.status_code == 204

        stmt = select(ProjectDocument).where(
            ProjectDocument.project_id == test_project.id,
            ProjectDocument.document_id == test_document.id,
        )
        result = await db.execute(stmt)
        assert len(result.scalars().all()) == 1

        await db.refresh(test_project)
        assert test_project.document_count == 1

    async def test_list_project_documents(self, client, db, test_project, test_document):
        from backend.models.project import ProjectDocument
        pd = ProjectDocument(project_id=test_project.id, document_id=test_document.id)
        db.add(pd)
        await db.commit()

        resp = await client.get(f"/api/v1/projects/{test_project.id}/documents")
        assert resp.status_code == 200
        assert len(resp.json()) == 1

    async def test_remove_document(self, client, db, test_project, test_document):
        from backend.models.project import ProjectDocument
        pd = ProjectDocument(project_id=test_project.id, document_id=test_document.id)
        db.add(pd)
        test_project.document_count = 1
        await db.commit()

        resp = await client.delete(
            f"/api/v1/projects/{test_project.id}/documents/{test_document.id}"
        )
        assert resp.status_code == 204


class TestProjectChatSessions:
    async def test_create_chat_session(self, client, test_project):
        resp = await client.post(
            f"/api/v1/projects/{test_project.id}/chat/sessions",
            json={"session_type": "general"},
        )
        assert resp.status_code == 201

    async def test_list_chat_sessions(self, client, test_project):
        resp = await client.get(
            f"/api/v1/projects/{test_project.id}/chat/sessions"
        )
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)


class TestProjectMaterials:
    async def test_list_project_materials_uses_stable_material_schema(
        self,
        client,
        db,
        test_material,
        test_document,
    ):
        test_material.source_document_ids = [test_document.id]
        test_material.package_id = "pkg_123"
        test_material.blueprint_id = "bp_123"
        test_material.generation_stats = {
            "canonical_projection_dirty": False,
            "config_warnings": ["warn"],
        }
        await db.commit()

        resp = await client.get(f"/api/v1/projects/{test_material.project_id}/materials")

        assert resp.status_code == 200
        body = resp.json()
        assert len(body) == 1
        assert body[0]["id"] == str(test_material.id)
        assert body[0]["package_id"] == "pkg_123"
        assert "source_document_ids" not in body[0]
        assert "generation_stats" not in body[0]
