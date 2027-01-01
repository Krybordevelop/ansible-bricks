"""Pydantic v2 schemas and identifier validators for Ansible inventory endpoints."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

VarSourceLayer = Literal[
    "group_vars_all",
    "inventory_all",
    "group_vars",
    "inventory_group",
    "inventory_host",
    "host_vars",
]

GROUP_NAME_PATTERN = r"^(?![-.])[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$"
HOST_NAME_PATTERN = r"^(?![-.])[A-Za-z0-9_][A-Za-z0-9_.-]{0,252}$"

_GROUP_NAME_RE = re.compile(r"\A[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}\Z")
_HOST_NAME_RE = re.compile(r"\A[A-Za-z0-9_][A-Za-z0-9_.-]{0,252}\Z")


def _validate_identifier_value(
    value: str,
    *,
    pattern: re.Pattern[str],
    max_length: int,
    label: str,
) -> str:
    """Validate an Ansible group or host identifier, raising ValueError on invalid input."""
    if not value:
        raise ValueError(f"{label} must not be empty.")
    if len(value) > max_length:
        raise ValueError(f"{label} must be at most {max_length} characters.")
    if "\x00" in value:
        raise ValueError(f"{label} must not contain null bytes.")
    if "/" in value or "\\" in value or ":" in value:
        raise ValueError(f"{label} must not contain '/', '\\\\', or ':'.")
    if ".." in value:
        raise ValueError(f"{label} must not contain '..'.")
    if value.startswith("-") or value.startswith(".") or value.endswith("."):
        raise ValueError(f"{label} must not start with '-' or '.' or end with '.'.")
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError(f"{label} must not contain whitespace or control characters.")
    if value == "_meta":
        raise ValueError(f"{label} '_meta' is reserved.")
    if not pattern.fullmatch(value):
        raise ValueError(
            f"{label} must start with an alphanumeric character or '_' and contain only "
            "alphanumeric characters, '_', '.', or '-'."
        )
    return value


def validate_group_name_value(value: str) -> str:
    """Validate a group identifier for Pydantic models."""
    return _validate_identifier_value(
        value,
        pattern=_GROUP_NAME_RE,
        max_length=128,
        label="Group name",
    )


def validate_host_name_value(value: str) -> str:
    """Validate a host identifier for Pydantic models."""
    return _validate_identifier_value(
        value,
        pattern=_HOST_NAME_RE,
        max_length=253,
        label="Host name",
    )


class InventoryGroupNode(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    children: list[str]
    hosts: list[str]
    vars: dict[str, Any]
    parent_groups: list[str]


class InventoryHostNode(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    groups: list[str]
    vars: dict[str, Any]


class InventoryEdge(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    source: str
    target: str
    kind: Literal["group_child", "group_host"]


class InventoryTopologyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    inventory_path: str
    groups: list[InventoryGroupNode]
    hosts: list[InventoryHostNode]
    edges: list[InventoryEdge]


class VarOverrideEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    value: Any
    source_layer: VarSourceLayer
    source_path: str
    source_entity: str | None


class VariableProvenanceEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    value: Any
    source_layer: VarSourceLayer
    source_path: str
    source_entity: str | None
    overridden: list[VarOverrideEntry]


class EffectiveVarsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    target: str
    target_type: Literal["host", "group"]
    inventory_path: str
    group_chain: list[str]
    effective_vars: dict[str, Any]
    variables: list[VariableProvenanceEntry]


class InventoryGroupUpsertRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    parent_group: str | None = Field(default=None, max_length=128)
    vars: dict[str, Any] | None = None
    replace_vars: bool = False

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return validate_group_name_value(value)

    @field_validator("parent_group")
    @classmethod
    def validate_parent_group(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_group_name_value(value)


class InventoryGroupMutationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    inventory_path: str
    name: str
    parent_group: str | None
    vars: dict[str, Any]
    created: bool


class InventoryHostUpsertRequest(BaseModel):
    name: str = Field(min_length=1, max_length=253)
    group: str = Field(default="all", min_length=1, max_length=128)
    vars: dict[str, Any] | None = None
    replace_vars: bool = False

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return validate_host_name_value(value)

    @field_validator("group")
    @classmethod
    def validate_group(cls, value: str) -> str:
        return validate_group_name_value(value)


class InventoryHostMutationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    inventory_path: str
    name: str
    group: str
    vars: dict[str, Any]
    created: bool


class InventoryVarsFileWriteRequest(BaseModel):
    vars: dict[str, Any]


class InventoryVarsFileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    target: str
    scope: Literal["group", "host"]
    path: str
    vars: dict[str, Any]
    raw_yaml: str | None
    is_directory: bool
    source_paths: list[str]
    created: bool | None = None
