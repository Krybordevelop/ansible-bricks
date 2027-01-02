"""Pydantic v2 schemas for Dynamic Ansible Module Catalog endpoints."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from app.schemas.users import UTCDatetime

ModuleCategory = Literal[
    "packages",
    "services",
    "files",
    "system",
    "commands",
    "control",
    "network",
    "other",
]

MODULE_CATEGORIES: tuple[ModuleCategory, ...] = (
    "packages",
    "services",
    "files",
    "system",
    "commands",
    "control",
    "network",
    "other",
)


class ModuleCatalogItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    fqcn: str
    short_name: str
    collection: str
    short_description: str
    category: ModuleCategory
    is_curated: bool


class ModuleCatalogListResponse(BaseModel):
    items: list[ModuleCatalogItem]
    total: int
    curated_count: int
    categories: list[ModuleCategory]
    cached: bool


class ModuleOptionSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    type: str
    elements: str | None = None
    required: bool = False
    default: Any = None
    choices: list[Any] | None = None
    description: list[str]
    aliases: list[str]
    suboptions: list[ModuleOptionSchema] | None = None


ModuleOptionSchema.model_rebuild()


class ModuleDetailResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    fqcn: str
    short_name: str
    collection: str
    short_description: str
    description: list[str]
    category: ModuleCategory
    is_curated: bool
    options: list[ModuleOptionSchema]
    examples: str | None = None


class ModuleCatalogRefreshResponse(BaseModel):
    refreshed: bool
    total: int
    curated_count: int
    refreshed_at: UTCDatetime
