"""Tests for search endpoint."""

from unittest.mock import AsyncMock, patch


class TestSearch:
    async def test_search_requires_query(self, client):
        resp = await client.get("/api/v1/search")
        assert resp.status_code == 422  # missing required q param

    @patch("backend.routers.search.search", new_callable=AsyncMock)
    async def test_search_returns_grouped_results(self, mock_search, client):
        mock_search.return_value = {
            "documents": [{"id": "d1", "title": "Doc 1", "rank": 0.5}],
            "materials": [],
            "modules": [],
        }
        resp = await client.get("/api/v1/search?q=test")
        assert resp.status_code == 200
        body = resp.json()
        assert "documents" in body
        assert "materials" in body
        assert "modules" in body

    @patch("backend.routers.search.search", new_callable=AsyncMock)
    async def test_search_empty_results(self, mock_search, client):
        mock_search.return_value = {
            "documents": [],
            "materials": [],
            "modules": [],
        }
        resp = await client.get("/api/v1/search?q=nonexistent_term_xyz")
        assert resp.status_code == 200
        body = resp.json()
        assert body["documents"] == []

    @patch("backend.routers.search.search", new_callable=AsyncMock)
    async def test_search_with_type_filter(self, mock_search, client):
        mock_search.return_value = {
            "documents": [],
            "materials": [],
            "modules": [],
        }
        resp = await client.get("/api/v1/search?q=test&types=documents")
        assert resp.status_code == 200
        body = resp.json()
        assert "documents" in body
