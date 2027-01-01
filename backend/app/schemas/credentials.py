"""Fernet-encrypted SSH credential Pydantic v2 request and metadata-only response schemas."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.db.models import Credential, CredentialKind
from app.schemas.users import UTCDatetime


class CredentialResponse(BaseModel):
    """Metadata-only representation of a stored credential (never exposes secret/ciphertext)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID | None
    name: str
    kind: CredentialKind
    username: str | None
    has_secret: bool = True
    created_by: uuid.UUID | None
    created_at: UTCDatetime
    updated_at: UTCDatetime

    @classmethod
    def from_orm_credential(cls, credential: Credential) -> CredentialResponse:
        return cls(
            id=credential.id,
            project_id=credential.project_id,
            name=credential.name,
            kind=CredentialKind(credential.kind),
            username=credential.username,
            has_secret=bool(credential.encrypted_secret),
            created_by=credential.created_by,
            created_at=credential.created_at,
            updated_at=credential.updated_at,
        )


class CredentialListResponse(BaseModel):
    items: list[CredentialResponse]
    total: int


class CredentialCreateRequest(BaseModel):
    project_id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=200)
    kind: CredentialKind
    username: str | None = Field(default=None, max_length=128)
    secret: str = Field(min_length=1, max_length=65536, repr=False)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Credential name must not be blank.")
        return stripped

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class CredentialUpdateRequest(BaseModel):
    project_id: uuid.UUID | None = None
    name: str | None = Field(default=None, min_length=1, max_length=200)
    username: str | None = Field(default=None, max_length=128)
    secret: str | None = Field(default=None, min_length=1, max_length=65536, repr=False)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Credential name must not be blank.")
        return stripped

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @model_validator(mode="after")
    def validate_non_null_required_fields(self) -> CredentialUpdateRequest:
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("Credential name cannot be null.")
        if "secret" in self.model_fields_set and self.secret is None:
            raise ValueError("Credential secret cannot be null.")
        return self
