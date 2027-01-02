"""Pydantic v2 schemas for Playbook CRUD, YAML validation, and Local Roles discovery."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.errors import ErrorResponse
from app.schemas.users import UTCDatetime


class PlaybookDiagnostic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    line: int | None = None
    column: int | None = None
    message: str
    code: str


class PlaybookValidationResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    valid: bool
    errors: list[PlaybookDiagnostic]
    warnings: list[PlaybookDiagnostic]
    plays_count: int
    play_names: list[str]


class PlaybookSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    path: str
    name: str
    size_bytes: int
    updated_at: UTCDatetime
    valid: bool
    plays_count: int
    play_names: list[str]
    error: str | None = None


class PlaybookListResponse(BaseModel):
    items: list[PlaybookSummary]
    total: int


class PlaybookDetailResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    path: str
    name: str
    content: str
    size_bytes: int
    updated_at: UTCDatetime
    validation: PlaybookValidationResult


class PlaybookCreateRequest(BaseModel):
    path: str | None = Field(default=None, max_length=512)
    name: str | None = Field(default=None, max_length=255)
    content: str | None = None

    @field_validator("path")
    @classmethod
    def normalize_path(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @model_validator(mode="after")
    def require_path_or_name(self) -> PlaybookCreateRequest:
        if self.path is None and self.name is None:
            raise ValueError("Either 'path' or 'name' must be provided.")
        return self


class PlaybookUpdateRequest(BaseModel):
    content: str


class PlaybookValidateRequest(BaseModel):
    content: str


class PlaybookYamlErrorResponse(ErrorResponse):
    errors: list[PlaybookDiagnostic]


class ProjectRoleSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    path: str
    description: str | None = None
    has_tasks: bool
    has_defaults: bool
    has_handlers: bool
    has_templates: bool
    has_vars: bool
    has_meta: bool
    default_var_keys: list[str]


class ProjectRolesResponse(BaseModel):
    roles: list[ProjectRoleSummary]
    total: int
