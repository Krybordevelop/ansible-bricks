"""User management request and response schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field

from app.core.security import ensure_utc
from app.db.models import UserRole


def _ensure_utc_dt(value: datetime) -> datetime:
    normalized = ensure_utc(value)
    assert normalized is not None
    return normalized


UTCDatetime = Annotated[datetime, AfterValidator(_ensure_utc_dt)]


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str
    email: str
    role: UserRole
    is_active: bool
    created_at: UTCDatetime
    updated_at: UTCDatetime


class UserListResponse(BaseModel):
    items: list[UserResponse]
    total: int


class UserCreateRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    role: UserRole
    is_active: bool = True


class UserUpdateRequest(BaseModel):
    email: EmailStr | None = None
    role: UserRole | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=10, max_length=128)
