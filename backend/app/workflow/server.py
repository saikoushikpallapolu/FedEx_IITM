"""Loopback-only reference service. Writes are restricted to Relay's own history."""

import asyncio
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .contracts import LABELS, TOOLS, Bundle
from .graph import investigate
from .model import GeminiAdapter, configured
from .playbooks import BOOKS
from .scenarios import HUBS, SCENARIOS, simulate

ROOT = Path(__file__).resolve().parents[3]
DB = Path(os.environ.get("RELAY_HISTORY", ROOT / ".relay" / "runs.db"))
app = FastAPI(title="Relay · Shipment visibility", version="1.0")
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
)
slots = asyncio.Semaphore(4)


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.method == "POST":
        origin = request.headers.get("origin")
        if origin and urlparse(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "Cross-origin investigation blocked"}, 403)
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            return JSONResponse({"detail": "Use JSON"}, 415)
        if len(await request.body()) > 256000:
            return JSONResponse({"detail": "Observation bundle too large"}, 413)
    result = await call_next(request)
    result.headers["X-Content-Type-Options"] = "nosniff"
    result.headers["X-Frame-Options"] = "DENY"
    result.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api"):
        result.headers["Cache-Control"] = "no-store"
    return result


@app.exception_handler(RequestValidationError)
async def validation(request, exc):
    return JSONResponse(
        {
            "detail": "Invalid input. Check alert scope, timestamps and connector fields."
        },
        422,
    )


def connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB, timeout=4)
    c.execute("CREATE TABLE IF NOT EXISTS history(id TEXT PRIMARY KEY, payload TEXT)")
    return c


def summary(r):
    return {
        key: r[key]
        for key in (
            "id",
            "created_at",
            "alert",
            "status",
            "severity",
            "affected_updates",
            "lag",
            "root_causes",
            "usage",
            "source",
            "failure_domains",
        )
    }


def save(r):
    with closing(connect()) as c, c:
        c.execute(
            "INSERT INTO history VALUES(?,?)", (r["id"], json.dumps(r, allow_nan=False))
        )
        c.execute(
            "DELETE FROM history WHERE rowid NOT IN (SELECT rowid FROM history ORDER BY rowid DESC LIMIT 100)"
        )
    return r


class Simulation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario: str = "quota"
    site: str = "MEM"
    withhold: bool = False
    volume: int = Field(ge=1, le=100000, default=1840)
    gemini: bool = False


@app.get("/api/config")
def config():
    return dict(
        hubs=HUBS,
        scenarios=SCENARIOS,
        gemini=configured(),
        tools=LABELS,
        books=[
            dict(
                domain=b.domain,
                title=b.title,
                tools=b.tools,
                rival=b.rival,
                effect=b.effect,
            )
            for b in BOOKS
        ],
    )


async def execute(bundle, use_model, source):
    if use_model and not configured():
        raise HTTPException(409, "Gemini is not configured on this server.")
    if slots.locked():
        raise HTTPException(429, "Investigation capacity reached. Please retry.")
    async with slots:
        model = GeminiAdapter.from_env(timeout_seconds=6) if use_model else None
        r = await investigate(bundle.alert, bundle, model=model)
        r["source"] = source
        return await asyncio.to_thread(save, r)


@app.post("/api/simulate")
async def launch(body: Simulation):
    if body.scenario not in SCENARIOS or body.site not in HUBS:
        raise HTTPException(422, "Unknown hub or scenario")
    bundle = simulate(body.scenario, body.site, body.withhold, body.volume)
    return await execute(bundle, body.gemini, "Simulation")


@app.post("/api/investigate")
async def inspect(bundle: Bundle, gemini: bool = False):
    if set(bundle.observations) - set(TOOLS):
        raise HTTPException(422, "Unsupported observation source")
    return await execute(bundle, gemini, "Snapshot")


@app.get("/api/runs")
def history():
    with closing(connect()) as c:
        return [
            summary(json.loads(row[0]))
            for row in c.execute("SELECT payload FROM history ORDER BY rowid DESC")
        ]


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    with closing(connect()) as c:
        item = c.execute("SELECT payload FROM history WHERE id=?", (run_id,)).fetchone()
    if not item:
        raise HTTPException(404, "Investigation unavailable")
    return json.loads(item[0])


@app.post("/api/runs/{run_id}/review")
def review(run_id: str, body: dict):
    if body.get("decision") not in ("acknowledge", "reopen", "reject"):
        raise HTTPException(422, "Invalid review decision")
    from datetime import datetime, timezone

    with closing(connect()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT payload FROM history WHERE id=?", (run_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Investigation unavailable")
        r = json.loads(row[0])
        r.setdefault("reviews", []).append(
            dict(decision=body["decision"], at=datetime.now(timezone.utc).isoformat())
        )
        c.execute("UPDATE history SET payload=? WHERE id=?", (json.dumps(r), run_id))
    return r


app.mount(
    "/",
    StaticFiles(directory=ROOT / "frontend/dist", html=True, check_dir=False),
    name="dashboard",
)
