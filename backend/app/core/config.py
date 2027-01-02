"""Environment-driven application settings for Ansiblete backend."""

from __future__ import annotations

import secrets
from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    app_name: str = "Ansiblete API"
    app_version: str = "0.1.0"
    api_v1_prefix: str = "/api/v1"
    projects_dir: str = Field(default="/var/lib/ansiblete/projects", alias="ANSIBLETE_PROJECTS_DIR")
    project_file_max_bytes: int = Field(
        default=1_048_576,
        ge=1024,
        alias="ANSIBLETE_MAX_FILE_SIZE_BYTES",
    )
    inventory_command_timeout_seconds: int = Field(
        default=15,
        ge=1,
        le=120,
        alias="ANSIBLETE_INVENTORY_TIMEOUT_SECONDS",
    )
    module_catalog_timeout_seconds: int = Field(
        default=30,
        ge=1,
        le=120,
        alias="ANSIBLETE_MODULE_CATALOG_TIMEOUT_SECONDS",
    )
    cors_origins_raw: str = Field(
        default="http://localhost:8080,http://localhost:5173",
        alias="CORS_ORIGINS",
    )

    # Database
    database_url: str = Field(
        default="postgresql+asyncpg://localhost:5432/ansiblete",
        alias="DATABASE_URL",
    )

    # Authentication & Cryptography
    jwt_secret_key: str = Field(
        default_factory=lambda: secrets.token_hex(32),
        alias="JWT_SECRET_KEY",
    )
    jwt_access_ttl_minutes: int = Field(default=15, ge=1, alias="JWT_ACCESS_TTL_MINUTES")
    jwt_refresh_ttl_days: int = Field(default=7, ge=1, alias="JWT_REFRESH_TTL_DAYS")
    fernet_key: str | None = Field(default=None, alias="FERNET_KEY")
    pat_hash_pepper: str | None = Field(default=None, alias="PAT_HASH_PEPPER")

    # Refresh Cookie Settings
    cookie_secure: bool = Field(default=False, alias="COOKIE_SECURE")
    cookie_samesite: Literal["lax", "strict", "none"] = Field(
        default="lax",
        alias="COOKIE_SAMESITE",
    )
    refresh_cookie_name: str = Field(
        default="ansiblete_refresh_token",
        alias="REFRESH_COOKIE_NAME",
    )

    # Bootstrap Admin
    bootstrap_admin_username: str = Field(default="admin", alias="BOOTSTRAP_ADMIN_USERNAME")
    bootstrap_admin_email: str = Field(
        default="admin@ansiblete.local",
        alias="BOOTSTRAP_ADMIN_EMAIL",
    )
    bootstrap_admin_password: str | None = Field(
        default=None,
        alias="BOOTSTRAP_ADMIN_PASSWORD",
    )
    bootstrap_on_startup: bool = Field(default=True, alias="BOOTSTRAP_ON_STARTUP")

    @property
    def cors_origins(self) -> list[str]:
        origins = [o.strip() for o in self.cors_origins_raw.split(",") if o.strip()]
        # Never allow wildcard '*' when allow_credentials=True
        return [o for o in origins if o != "*"]

    @property
    def effective_token_pepper(self) -> str:
        """Return configured PAT/token pepper, falling back to JWT secret key."""
        if self.pat_hash_pepper and self.pat_hash_pepper.strip():
            return self.pat_hash_pepper.strip()
        return self.jwt_secret_key


@lru_cache
def get_settings() -> Settings:
    return Settings()
