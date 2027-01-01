"""Bootstrap tests for Ansiblete backend health and OpenAPI schema."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest.mark.anyio
async def test_health_endpoint() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "ansiblete-backend",
        "version": "0.1.0",
    }


@pytest.mark.anyio
async def test_openapi_docs_exposed() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        schema_res = await client.get("/api/v1/openapi.json")
        docs_res = await client.get("/api/v1/docs")

    assert schema_res.status_code == 200
    assert schema_res.json()["info"]["title"] == "Ansiblete API"
    assert docs_res.status_code == 200
