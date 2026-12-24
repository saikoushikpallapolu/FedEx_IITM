"""Single-process Render entry point behind the Relay Pages gateway."""
import asyncio
import json
import os
import re
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

settings = Path(os.getenv("RELAY_SECRET_FILE", "/etc/secrets/relay.json"))
os.environ.update(json.loads(settings.read_text()))
ca = str(Path("hosting/supabase.crt").resolve())
os.environ.update(RELAY_CA_FILE=ca, RELAY_GUESTS="1", RELAY_HISTORY="/tmp/relay-private/runs.db")
os.environ["RELAY_STATE_DSN"] = os.environ["RELAY_STATE_DSN"].replace("sslrootcert=system", "sslrootcert=" + ca)
from . import connected, server  # noqa: E402


def reserve():
    with connected.state() as db:
        return db.execute("""
            INSERT INTO relay_private.gemini_budget AS b VALUES ((now() AT TIME ZONE 'UTC')::date,1)
            ON CONFLICT(day) DO UPDATE SET used=b.used+1 WHERE b.used<20 RETURNING used
        """).fetchone()


async def budget():
    try:
        ok = await asyncio.to_thread(reserve)
    except Exception:
        ok = False
    if not ok:
        raise HTTPException(429, "Gemini budget unavailable or used up (20/day). Select Local and retry.")


server.reserve_model = budget


async def poll():
    while True:
        try:
            if await asyncio.to_thread(connected.tick):
                continue
            for file in server.DB.parent.glob("*.sqlite"):
                if time.time() - file.stat().st_mtime > 86400:
                    file.unlink(missing_ok=True)
        except Exception:
            print("Monitor tick unavailable", flush=True)
        await asyncio.sleep(5)


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(poll())
    try:
        yield
    finally:
        task.cancel()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def gateway(request: Request, call_next):
    if request.url.path == "/health":
        return JSONResponse({"ok": True})
    sid = request.headers.get("x-relay-visitor", "")
    if not re.fullmatch("[a-f0-9]{32}", sid) or not secrets.compare_digest(
        request.headers.get("x-relay-gateway", "").encode(), os.environ["GATEWAY"].encode()
    ):
        return JSONResponse({}, 403)
    server.visitor.set(sid)
    request.scope["query_string"] = b""
    request.scope["headers"] = [(k,v) for k,v in request.scope["headers"]
                                if k not in (b"host", b"origin", b"x-relay-gateway")] + [(b"host", b"127.0.0.1")]
    try:
        return await call_next(request)
    except Exception:
        return JSONResponse({"detail":"Service temporarily unavailable"}, 503)


async def dispatch(scope, receive, send):
    path = scope["path"]
    if path.startswith("/api/connections"):
        target = connected.app
    elif re.fullmatch(r"/api/(config|line(/inject|/restore)?|simulate|analytics|investigate|runs(/INC-[A-F0-9]{10}(/review)?)?)", path):
        target = server.app
    else:
        target = JSONResponse({}, 404)
    await target(scope, receive, send)


app.mount("/", dispatch)
