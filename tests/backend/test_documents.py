"""Tests for document CRUD routes."""

import uuid

import pytest


class TestListDocuments:
    async def test_empty_list(self, client):
        resp = await client.get("/api/v1/documents")
        assert resp.status_code == 200
        assert resp.json() == []

    async def test_list_returns_user_documents(self, client, test_document):
        resp = await client.get("/api/v1/documents")
        assert resp.status_code == 200
        docs = resp.json()
        assert len(docs) == 1
        assert docs[0]["id"] == str(test_document.id)
        assert docs[0]["filename"] == "test-doc.pdf"

    async def test_filter_by_status(self, client, test_document):
        resp = await client.get("/api/v1/documents?status=uploaded")
        assert resp.status_code == 200
        assert len(resp.json()) == 1

        resp = await client.get("/api/v1/documents?status=ready")
        assert resp.status_code == 200
        assert len(resp.json()) == 0


class TestUploadDocument:
    async def test_upload_pdf(self, client):
        resp = await client.post(
            "/api/v1/documents",
            files={"file": ("report.pdf", b"%PDF-1.4 fake content", "application/pdf")},
        )
        assert resp.status_code == 201
        body = resp.json()
        assert "document_id" in body
        assert body["status"] == "uploaded"

    async def test_upload_unsupported_type(self, client):
        resp = await client.post(
            "/api/v1/documents",
            files={"file": ("script.py", b"print('hi')", "text/x-python")},
        )
        assert resp.status_code == 415


class TestGetDocument:
    async def test_get_existing(self, client, test_document):
        resp = await client.get(f"/api/v1/documents/{test_document.id}")
        assert resp.status_code == 200
        assert resp.json()["original_filename"] == "test-doc.pdf"

    async def test_get_nonexistent(self, client):
        resp = await client.get(f"/api/v1/documents/{uuid.uuid4()}")
        assert resp.status_code == 404


class TestDeleteDocument:
    async def test_delete_existing(self, client, test_document, mock_minio):
        resp = await client.delete(f"/api/v1/documents/{test_document.id}")
        assert resp.status_code == 204
        mock_minio.remove_object.assert_called_once()

    async def test_delete_nonexistent(self, client):
        resp = await client.delete(f"/api/v1/documents/{uuid.uuid4()}")
        assert resp.status_code == 404


class TestKnowledgeEndpoints:
    async def test_knowledge_summary(self, client, test_document):
        resp = await client.get(f"/api/v1/documents/{test_document.id}/knowledge")
        assert resp.status_code == 200
        body = resp.json()
        assert "entity_count" in body
        assert "relation_count" in body

    async def test_knowledge_graph(self, client, test_document):
        resp = await client.get(f"/api/v1/documents/{test_document.id}/knowledge/graph")
        assert resp.status_code == 200
        body = resp.json()
        assert body == {"nodes": [], "edges": []}
