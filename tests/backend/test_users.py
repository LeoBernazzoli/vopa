"""Tests for user profile, preferences, and GDPR endpoints."""

import uuid
from datetime import datetime, timezone

from backend.models.user import User, UserPreferences


class TestGetMe:
    async def test_returns_current_user(self, client, test_user):
        resp = await client.get("/api/v1/users/me")
        assert resp.status_code == 200
        body = resp.json()
        assert body["email"] == "test@example.com"
        assert body["name"] == "Test"
        assert body["surname"] == "User"
        assert body["is_active"] is True


class TestUpdateMe:
    async def test_update_name(self, client, test_user):
        resp = await client.put(
            "/api/v1/users/me",
            json={"name": "Updated"},
        )
        assert resp.status_code == 200
        assert resp.json()["name"] == "Updated"
        assert resp.json()["surname"] == "User"  # unchanged

    async def test_update_company(self, client, test_user):
        resp = await client.put(
            "/api/v1/users/me",
            json={"company": "ACME Corp"},
        )
        assert resp.status_code == 200
        assert resp.json()["company"] == "ACME Corp"


class TestPreferences:
    async def test_get_preferences_creates_defaults(self, client, test_user):
        resp = await client.get("/api/v1/users/me/preferences")
        assert resp.status_code == 200
        body = resp.json()
        assert body["language"] == "it"
        assert body["ui_theme"] == "light"
        assert body["notifications_enabled"] is True

    async def test_update_preferences(self, client, test_user):
        # First call creates defaults
        await client.get("/api/v1/users/me/preferences")

        resp = await client.put(
            "/api/v1/users/me/preferences",
            json={"language": "en", "ui_theme": "dark"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["language"] == "en"
        assert body["ui_theme"] == "dark"


class TestGDPRDelete:
    async def test_delete_requires_confirm(self, client, test_user):
        resp = await client.request(
            "DELETE",
            "/api/v1/users/me",
            json={"confirm": False},
        )
        assert resp.status_code == 400

    async def test_delete_with_confirm(self, client, test_user):
        resp = await client.request(
            "DELETE",
            "/api/v1/users/me",
            json={"confirm": True},
        )
        assert resp.status_code == 202
        body = resp.json()
        assert "deletion" in body["detail"].lower()

    async def test_delete_already_inactive(self, client, db, test_user):
        test_user.is_active = False
        await db.commit()

        resp = await client.request(
            "DELETE",
            "/api/v1/users/me",
            json={"confirm": True},
        )
        assert resp.status_code == 409
