"""Audit log response schemas."""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.schemas.users import UTCDatetime


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    actor_user_id: uuid.UUID | None
    actor_token_id: uuid.UUID | None
    action: str
    resource_type: str
    resource_id: str | None
    metadata_json: dict[str, Any] | None
    ip_address: str | None
    created_at: UTCDatetime


class AuditLogListResponse(BaseModel):
    items: list[AuditLogResponse]
    total: int
