"""Project CRUD and project file browser/content Pydantic v2 schemas."""

from __future__ import annotations

import re
import uuid
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.users import UTCDatetime
from app.services.project_files import PROJECT_SLUG_PATTERN

_STRICT_SLUG_RE = re.compile(r"\A[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?\Z")
_SCP_GIT_URL_RE = re.compile(
    r"\A[a-zA-Z0-9._-]+@[a-zA-Z0-9](?:[a-zA-Z0-9.-]*[a-zA-Z0-9])?:[a-zA-Z0-9._/~-]+\Z"
)
_ALLOWED_GIT_SCHEMES = frozenset({"https", "http", "ssh"})


def _validate_git_remote_url(value: str | None) -> str | None:
    if value is None:
        return None
    if value == "":
        return None
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError("Git remote URL must not contain whitespace or control characters.")
    if value.startswith("-"):
        raise ValueError("Git remote URL must not start with '-'.")

    if "://" in value:
        parsed = urlparse(value)
        if parsed.scheme.lower() not in _ALLOWED_GIT_SCHEMES:
            raise ValueError("Git remote URL scheme must be https, http, or ssh.")
        if not parsed.hostname or parsed.hostname.startswith("-"):
            raise ValueError("Git remote URL must contain a valid hostname.")
        return value

    if _SCP_GIT_URL_RE.fullmatch(value):
        _, _, repo_path = value.partition(":")
        if repo_path.startswith("-") or ".." in repo_path.split("/"):
            raise ValueError("Git remote URL path is invalid.")
        return value

    raise ValueError("Git remote URL must use https://, http://, ssh://, or git@host:path format.")


class ProjectLayoutStatus(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    root_exists: bool
    ansible_cfg: bool
    inventory: bool
    group_vars: bool
    host_vars: bool
    playbooks: bool
    roles: bool


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    name: str
    description: str | None
    default_inventory: str | None
    git_remote_url: str | None
    created_by: uuid.UUID | None
    created_at: UTCDatetime
    updated_at: UTCDatetime


class ProjectDetailResponse(ProjectResponse):
    layout: ProjectLayoutStatus


class ProjectListResponse(BaseModel):
    items: list[ProjectResponse]
    total: int


class ProjectCreateRequest(BaseModel):
    slug: str = Field(min_length=1, max_length=64, pattern=PROJECT_SLUG_PATTERN)
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    default_inventory: str | None = Field(default="inventory/hosts.yml", max_length=255)
    git_remote_url: str | None = Field(default=None, max_length=512)

    @field_validator("slug")
    @classmethod
    def validate_slug(cls, value: str) -> str:
        if "\x00" in value or not _STRICT_SLUG_RE.fullmatch(value):
            raise ValueError(
                "Slug must be 1-64 lowercase alphanumeric characters or internal hyphens."
            )
        return value

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Project name must not be blank.")
        return stripped

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("default_inventory")
    @classmethod
    def validate_default_inventory(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("git_remote_url")
    @classmethod
    def validate_git_remote_url(cls, value: str | None) -> str | None:
        return _validate_git_remote_url(value)


class ProjectUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    default_inventory: str | None = Field(default=None, max_length=255)
    git_remote_url: str | None = Field(default=None, max_length=512)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Project name must not be blank.")
        return stripped

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("default_inventory")
    @classmethod
    def validate_default_inventory(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("git_remote_url")
    @classmethod
    def validate_git_remote_url(cls, value: str | None) -> str | None:
        return _validate_git_remote_url(value)

    @model_validator(mode="after")
    def validate_non_null_name(self) -> ProjectUpdateRequest:
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("Project name cannot be null.")
        return self


class ProjectFileEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    path: str
    name: str
    kind: Literal["file", "directory"]
    size_bytes: int | None
    modified_at: UTCDatetime | None


class ProjectFileListResponse(BaseModel):
    path: str
    items: list[ProjectFileEntry]
    total: int
    truncated: bool


class ProjectFileContentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    path: str
    content: str
    size_bytes: int
    modified_at: UTCDatetime


class ProjectFileWriteRequest(BaseModel):
    path: str = Field(min_length=1, max_length=512)
    content: str


class ProjectFileWriteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    path: str
    size_bytes: int
    modified_at: UTCDatetime
    created: bool
