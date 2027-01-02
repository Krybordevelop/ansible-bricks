"""Structured application errors and FastAPI exception handlers."""

from __future__ import annotations

import logging
from enum import StrEnum
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


class ErrorCode(StrEnum):
    AUTH_INVALID_CREDENTIALS = "AUTH_INVALID_CREDENTIALS"
    AUTH_TOKEN_MISSING = "AUTH_TOKEN_MISSING"
    AUTH_TOKEN_INVALID = "AUTH_TOKEN_INVALID"
    AUTH_TOKEN_EXPIRED = "AUTH_TOKEN_EXPIRED"
    AUTH_REFRESH_MISSING = "AUTH_REFRESH_MISSING"
    AUTH_REFRESH_INVALID = "AUTH_REFRESH_INVALID"
    AUTH_REFRESH_EXPIRED = "AUTH_REFRESH_EXPIRED"
    AUTH_REFRESH_REUSED = "AUTH_REFRESH_REUSED"
    AUTH_USER_INACTIVE = "AUTH_USER_INACTIVE"
    AUTH_INSUFFICIENT_ROLE = "AUTH_INSUFFICIENT_ROLE"
    PAT_INVALID = "PAT_INVALID"
    PAT_EXPIRED = "PAT_EXPIRED"
    PAT_REVOKED = "PAT_REVOKED"
    PAT_NOT_FOUND = "PAT_NOT_FOUND"
    PAT_FORBIDDEN = "PAT_FORBIDDEN"
    USER_NOT_FOUND = "USER_NOT_FOUND"
    USER_CONFLICT = "USER_CONFLICT"
    USER_SELF_ACTION_FORBIDDEN = "USER_SELF_ACTION_FORBIDDEN"
    PROJECT_NOT_FOUND = "PROJECT_NOT_FOUND"
    PROJECT_SLUG_CONFLICT = "PROJECT_SLUG_CONFLICT"
    PROJECT_INVALID_SLUG = "PROJECT_INVALID_SLUG"
    PROJECT_PATH_INVALID = "PROJECT_PATH_INVALID"
    PROJECT_PATH_TRAVERSAL = "PROJECT_PATH_TRAVERSAL"
    PROJECT_FILE_NOT_FOUND = "PROJECT_FILE_NOT_FOUND"
    PROJECT_FILE_TOO_LARGE = "PROJECT_FILE_TOO_LARGE"
    PROJECT_FILE_INVALID_ENCODING = "PROJECT_FILE_INVALID_ENCODING"
    PROJECT_FILE_CONFLICT = "PROJECT_FILE_CONFLICT"
    PROJECT_FS_ERROR = "PROJECT_FS_ERROR"
    CREDENTIAL_NOT_FOUND = "CREDENTIAL_NOT_FOUND"
    CREDENTIAL_ENCRYPTION_NOT_CONFIGURED = "CREDENTIAL_ENCRYPTION_NOT_CONFIGURED"
    CREDENTIAL_DECRYPTION_FAILED = "CREDENTIAL_DECRYPTION_FAILED"
    INVENTORY_NOT_FOUND = "INVENTORY_NOT_FOUND"
    INVENTORY_INVALID_IDENTIFIER = "INVENTORY_INVALID_IDENTIFIER"
    INVENTORY_INVALID_YAML = "INVENTORY_INVALID_YAML"
    INVENTORY_PARSE_FAILED = "INVENTORY_PARSE_FAILED"
    INVENTORY_TIMEOUT = "INVENTORY_TIMEOUT"
    INVENTORY_EXECUTION_FAILED = "INVENTORY_EXECUTION_FAILED"
    INVENTORY_GROUP_NOT_FOUND = "INVENTORY_GROUP_NOT_FOUND"
    INVENTORY_HOST_NOT_FOUND = "INVENTORY_HOST_NOT_FOUND"
    INVENTORY_RESERVED_GROUP = "INVENTORY_RESERVED_GROUP"
    INVENTORY_CYCLE_DETECTED = "INVENTORY_CYCLE_DETECTED"
    INVENTORY_VARS_NOT_FOUND = "INVENTORY_VARS_NOT_FOUND"
    PLAYBOOK_NOT_FOUND = "PLAYBOOK_NOT_FOUND"
    PLAYBOOK_ALREADY_EXISTS = "PLAYBOOK_ALREADY_EXISTS"
    PLAYBOOK_PATH_INVALID = "PLAYBOOK_PATH_INVALID"
    PLAYBOOK_YAML_INVALID = "PLAYBOOK_YAML_INVALID"
    MODULE_INVALID_FQCN = "MODULE_INVALID_FQCN"
    MODULE_NOT_FOUND = "MODULE_NOT_FOUND"
    MODULE_CATALOG_TIMEOUT = "MODULE_CATALOG_TIMEOUT"
    MODULE_CATALOG_UNAVAILABLE = "MODULE_CATALOG_UNAVAILABLE"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    INTERNAL_SERVER_ERROR = "INTERNAL_SERVER_ERROR"


class AppError(Exception):
    """Domain/HTTP error carrying a machine-readable error_code for i18n."""

    def __init__(
        self,
        status_code: int,
        error_code: ErrorCode,
        detail: str,
        headers: dict[str, str] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.error_code = error_code
        self.detail = detail
        self.headers = headers
        self.extra = extra


def _http_status_to_error_code(status_code: int) -> str:
    mapping: dict[int, str] = {
        400: "BAD_REQUEST",
        401: ErrorCode.AUTH_TOKEN_INVALID.value,
        403: ErrorCode.AUTH_INSUFFICIENT_ROLE.value,
        404: "NOT_FOUND",
        405: "METHOD_NOT_ALLOWED",
        409: "CONFLICT",
        422: ErrorCode.VALIDATION_ERROR.value,
        500: ErrorCode.INTERNAL_SERVER_ERROR.value,
    }
    return mapping.get(status_code, f"HTTP_{status_code}")


def register_exception_handlers(app: FastAPI) -> None:
    """Attach global structured JSON exception handlers to the FastAPI app."""

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        body: dict[str, Any] = {
            "error_code": exc.error_code.value,
            "detail": exc.detail,
        }
        if exc.extra:
            for key, value in exc.extra.items():
                if key not in ("error_code", "detail"):
                    body[key] = value
        return JSONResponse(
            status_code=exc.status_code,
            content=body,
            headers=exc.headers,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        _request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        error_code = _http_status_to_error_code(exc.status_code)
        detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error_code": error_code,
                "detail": detail,
            },
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        sanitized_errors: list[dict[str, object]] = []
        for err in exc.errors():
            loc: list[str | int] = [
                part if isinstance(part, int) else str(part) for part in err.get("loc", ())
            ]
            sanitized_errors.append(
                {
                    "loc": loc,
                    "msg": str(err.get("msg", "Invalid value")),
                    "type": str(err.get("type", "value_error")),
                }
            )
        return JSONResponse(
            status_code=422,
            content={
                "error_code": ErrorCode.VALIDATION_ERROR.value,
                "detail": "Request validation failed.",
                "errors": sanitized_errors,
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, _exc: Exception) -> JSONResponse:
        logger.exception("Unhandled exception while processing request")
        return JSONResponse(
            status_code=500,
            content={
                "error_code": ErrorCode.INTERNAL_SERVER_ERROR.value,
                "detail": "Internal server error.",
            },
        )
