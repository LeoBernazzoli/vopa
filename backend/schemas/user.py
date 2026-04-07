"""Pydantic v2 schemas for user endpoints."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    name: str | None = None
    surname: str | None = None
    company: str | None = None
    avatar_url: str | None = None
    role: str = "user"
    is_active: bool = True
    deleted_at: datetime | None = None
    last_login_at: datetime | None = None
    created_at: datetime


class UserUpdate(BaseModel):
    name: str | None = None
    surname: str | None = None
    company: str | None = None
    avatar_url: str | None = None


class UserPreferencesRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    language: str = "it"
    default_audience: str | None = None
    default_tone: str | None = None
    default_level: str | None = None
    ui_theme: str = "light"
    notifications_enabled: bool = True
    preferences_json: dict | None = None


class UserPreferencesUpdate(BaseModel):
    language: str | None = None
    default_audience: str | None = None
    default_tone: str | None = None
    default_level: str | None = None
    ui_theme: str | None = None
    notifications_enabled: bool | None = None
    preferences_json: dict | None = None
