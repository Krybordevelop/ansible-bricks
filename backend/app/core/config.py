"""Environment-driven application settings for Ansiblete backend."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Ansiblete API"
    app_version: str = "0.1.0"
    api_v1_prefix: str = "/api/v1"
    projects_dir: str = Field(default="/var/lib/ansiblete/projects", alias="ANSIBLETE_PROJECTS_DIR")
    cors_origins_raw: str = Field(
        default="http://localhost:8080,http://localhost:5173",
        alias="CORS_ORIGINS",
    )

    @property
    def cors_origins(self) -> list[str]:
        origins = [o.strip() for o in self.cors_origins_raw.split(",") if o.strip()]
        # Never allow wildcard '*' when allow_credentials=True
        return [o for o in origins if o != "*"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
