"""FastAPI backend for the isolated Ansiblete Conveyor Debug Web UI (port 8765)."""

from __future__ import annotations

import asyncio
import json
import mimetypes
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

try:
    from . import db, process_watch
except ImportError:  # pragma: no cover - direct script execution fallback
    import db  # type: ignore[no-redef]
    import process_watch  # type: ignore[no-redef]

FRONTEND_DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    yield


app = FastAPI(
    title="Ansiblete Conveyor Debug UI",
    description="Isolated observability and human-escalation dashboard for the Antigravity Agent Factory.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8765", "http://127.0.0.1:8765", "http://localhost:5174"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


class ApprovalRequest(BaseModel):
    action: Literal["approve_override", "retry_with_guidance", "abort_run"]
    guidance: str | None = Field(default=None, max_length=2000)
    actor: str = Field(default="human", min_length=1, max_length=64)


@app.get("/api/health")
def health():
    db.init_db()
    summary = db.list_runs(limit=1)
    return {
        "status": "ok",
        "service": "conveyor-debug-ui",
        "db_path": str(db.get_db_path()),
        "runs_total": summary["total"],
        "needs_human_count": summary["counts"].get("NEEDS_HUMAN", 0),
        "timestamp": db.utc_now(),
    }


@app.get("/api/runs")
def list_runs_endpoint(
    status: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
):
    return db.list_runs(status=status, search=search, limit=limit)


@app.get("/api/runs/{run_id}")
def get_run_endpoint(run_id: str):
    detail = db.get_run_detail(run_id)
    if not detail:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
    return detail


@app.get("/api/runs/{run_id}/events")
def get_run_events_endpoint(
    run_id: str,
    after_id: int = Query(default=0, ge=0),
    level: str | None = Query(default=None),
    source: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=300, ge=1, le=1000),
):
    events = db.get_events(
        run_id=run_id,
        after_id=after_id,
        level=level,
        source=source,
        search=search,
        limit=limit,
    )
    return {"run_id": run_id, "events": events}


@app.get("/api/events")
def get_all_events_endpoint(
    after_id: int = Query(default=0, ge=0),
    level: str | None = Query(default=None),
    source: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=300, ge=1, le=1000),
):
    events = db.get_events(
        run_id=None,
        after_id=after_id,
        level=level,
        source=source,
        search=search,
        limit=limit,
    )
    return {"events": events}


@app.get("/api/runs/{run_id}/gates")
def get_run_gates_endpoint(run_id: str):
    gates = db.get_run_gates(run_id)
    if not gates:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
    return gates


@app.post("/api/runs/{run_id}/approve")
def approve_run_endpoint(run_id: str, payload: ApprovalRequest):
    updated = db.record_approval(
        run_id=run_id,
        action=payload.action,
        guidance=payload.guidance,
        actor=payload.actor,
    )
    if not updated:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
    return {
        "ok": True,
        "action": payload.action,
        "run": updated,
    }


@app.get("/api/artifacts/{artifact_path:path}")
def get_artifact_endpoint(artifact_path: str):
    artifacts_root = db.get_artifacts_root().resolve()
    artifacts_root.mkdir(parents=True, exist_ok=True)
    target = (artifacts_root / artifact_path).resolve()

    if not target.is_relative_to(artifacts_root):
        raise HTTPException(status_code=403, detail="Invalid artifact path")
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Artifact not found")

    mime, _ = mimetypes.guess_type(str(target))
    return FileResponse(path=str(target), media_type=mime or "application/octet-stream")


@app.get("/api/processes")
def get_processes_endpoint(
    scope: Literal["workspace", "all"] = Query(default="workspace"),
    search: str | None = Query(default=None),
):
    return process_watch.get_process_snapshot(scope=scope, search=search)


@app.get("/api/processes/stream")
async def stream_processes_endpoint(
    request: Request,
    scope: Literal["workspace", "all"] = Query(default="workspace"),
    search: str | None = Query(default=None),
    interval: float = Query(default=2.0, ge=0.5, le=10.0),
):
    async def snapshot_generator():
        yield f"event: connected\ndata: {json.dumps({'scope': scope, 'interval': interval})}\n\n"
        while True:
            if await request.is_disconnected():
                break
            snapshot = await asyncio.to_thread(
                process_watch.get_process_snapshot, scope=scope, search=search
            )
            yield f"event: snapshot\ndata: {json.dumps(snapshot)}\n\n"
            await asyncio.sleep(interval)

    return StreamingResponse(
        snapshot_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/events/stream")
async def stream_events_endpoint(
    request: Request,
    run_id: str | None = Query(default=None),
    last_id: int = Query(default=0, ge=0),
):
    header_last_id = request.headers.get("last-event-id")
    cursor = last_id
    if header_last_id and header_last_id.isdigit():
        cursor = max(cursor, int(header_last_id))

    async def event_generator():
        nonlocal cursor
        ticks = 0
        yield f"event: connected\ndata: {json.dumps({'run_id': run_id, 'cursor': cursor})}\n\n"
        while True:
            if await request.is_disconnected():
                break
            rows = db.get_events(run_id=run_id, after_id=cursor, limit=100)
            if rows:
                for ev in rows:
                    cursor = max(cursor, int(ev["id"]))
                    yield f"id: {ev['id']}\nevent: log\ndata: {json.dumps(ev)}\n\n"
                ticks = 0
            else:
                ticks += 1
                if ticks >= 20:  # ~10s keepalive heartbeat
                    yield ": keepalive\n\n"
                    ticks = 0
            await asyncio.sleep(0.5)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


if (FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")


@app.get("/{full_path:path}", include_in_schema=False)
def serve_spa(full_path: str):
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API endpoint not found")

    if FRONTEND_DIST.is_dir():
        candidate = (FRONTEND_DIST / full_path).resolve()
        if full_path and candidate.is_relative_to(FRONTEND_DIST.resolve()) and candidate.is_file():
            return FileResponse(str(candidate))
        index_file = FRONTEND_DIST / "index.html"
        if index_file.is_file():
            return FileResponse(str(index_file))

    return HTMLResponse(
        """<!doctype html>
<html lang="en">
  <head><meta charset="utf-8"><title>Ansiblete Conveyor Debug UI</title></head>
  <body style="background:#0b1120;color:#e2e8f0;font-family:system-ui,sans-serif;padding:2rem;">
    <h1>Ansiblete Conveyor Debug UI</h1>
    <p>Frontend bundle not built yet. Run <code>cd tools/conveyor-ui/frontend &amp;&amp; npm install &amp;&amp; npm run build</code>.</p>
    <p>REST API is live at <a href="/api/health" style="color:#38bdf8">/api/health</a> and <a href="/api/runs" style="color:#38bdf8">/api/runs</a>.</p>
  </body>
</html>"""
    )
