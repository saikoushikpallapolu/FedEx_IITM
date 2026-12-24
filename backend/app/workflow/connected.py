"""Separate ASGI application. Never mount the simulator in this process."""

import json
import os
import secrets
import time
from datetime import UTC, datetime
from uuid import UUID

import httpx
import psycopg
from cryptography.fernet import Fernet
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, SecretStr

from . import discovery, monitors

app = FastAPI(openapi_url=None)
origin = os.getenv("RELAY_WEB_ORIGIN", "http://localhost:5173")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin],
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=[os.getenv("RELAY_API_HOST", "localhost"), "127.0.0.1", "testserver"],
)


@app.middleware("http")
async def boundary(request, call_next):
    if request.headers.get("origin", origin) != origin:
        return JSONResponse({}, 403)
    if request.method == "POST" and (
        not request.headers.get("content-length", "").isdigit()
        or int(request.headers["content-length"]) > 4096
    ):
        return JSONResponse({}, 413)
    try:
        response = await call_next(request)
    except Exception:  # noqa: BLE001 - keep provider errors and credentials private
        return JSONResponse({"detail": "Monitor service unavailable"}, 503)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse(
        {"detail": "Check connection fields and monitoring interval."}, 422
    )


def state():
    return psycopg.connect(
        os.environ["RELAY_STATE_DSN"], connect_timeout=5, prepare_threshold=None
    )


def cipher():
    return Fernet(os.environ["RELAY_MONITOR_KEY"].encode())


def owner(request: Request):
    bearer = request.headers.get("authorization", "")
    if not bearer.startswith("Bearer ") or len(bearer) > 8192:
        raise HTTPException(401, "Sign in first")
    response = httpx.get(
        os.environ["RELAY_AUTH_URL"].rstrip("/") + "/auth/v1/user",
        headers={
            "apikey": os.environ["RELAY_PUBLISHABLE_KEY"],
            "Authorization": bearer,
        },
        timeout=5,
    )
    if response.status_code != 200 or (response.json().get("is_anonymous", True) and os.getenv("RELAY_GUESTS") != "1"):
        raise HTTPException(401, "Sign in again")
    return str(UUID(response.json()["id"]))


authenticated = Depends(owner)


class Credentials(BaseModel):
    uri: SecretStr
    password: SecretStr = SecretStr("")


class Selection(BaseModel):
    preview: str = Field(pattern="^[a-f0-9]{32}$")
    target: str = Field(pattern="^[a-f0-9]{24}$")
    seconds: int = Field(strict=True, ge=10, le=604800)
    persistent: bool = False


def limit(db, user):
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (user,))
    count = db.execute(
        """SELECT count(*) FROM relay_private.sources WHERE owner_id=%s
        AND (expires IS NULL OR expires>now())""",
        (user,),
    ).fetchone()[0]
    if count:
        raise HTTPException(
            409,
            "Disconnect the active monitor or wait for the two-minute preview to expire.",
        )


@app.post("/api/connections/preview")
def preview(body: Credentials, user=authenticated):
    try:
        params = discovery.endpoint(
            body.uri.get_secret_value(), body.password.get_secret_value()
        )
    except ValueError:
        raise HTTPException(
            400,
            "Use a direct or Session pooler Supabase URI on port 5432 with a read-only login. Supabase owner and service roles are blocked.",
        )
    with state() as db:
        limit(db, user)
        try:
            graph = discovery.read(params)
        except (psycopg.Error, OSError, ValueError, OverflowError):
            raise HTTPException(
                400,
                "Check observer grants, network access, TLS and scope (400 columns maximum).",
            )
        choices = monitors.targets(graph)
        token = secrets.token_hex(16)
        if choices:
            encrypted = cipher().encrypt(json.dumps([user, params]).encode())
            db.execute(
                """INSERT INTO relay_private.sources(id,owner_id,credential,data,expires)
                VALUES (%s,%s,%s,%s,now()+interval '2 minutes')""",
                (token, user, encrypted, Jsonb(graph)),
            )
        return {"preview": token, "graph": graph, "targets": choices}


def unlock(owner_id, encrypted):
    who, params = json.loads(cipher().decrypt(bytes(encrypted)))
    if who != owner_id:
        raise ValueError
    return params


def save(db, ident, data, period):
    db.execute(
        """UPDATE relay_private.sources SET data=%s,
        due=clock_timestamp()+%s*interval '1 second', paused=%s WHERE id=%s""",
        (Jsonb(data), period * 2 ** min(4, data["failures"]), data["paused"], ident),
    )


@app.post("/api/connections")
def start(body: Selection, user=authenticated):
    with state() as db:
        row = db.execute(
            """SELECT credential,data FROM relay_private.sources WHERE id=%s AND owner_id=%s
            AND due IS NULL AND expires>now() FOR UPDATE""",
            (body.preview, user),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Preview expired or already used")
        secret, graph = row
        target = next(
            (t for t in monitors.targets(graph) if t["id"] == body.target), None
        )
        if not target:
            raise HTTPException(400, "Select a discovered target")
        data = monitors.initial(graph, target, body.seconds)
        monitors.poll(data, unlock(user, secret))
        db.execute(
            """UPDATE relay_private.sources SET expires=CASE WHEN %s THEN NULL
            ELSE clock_timestamp()+interval '15 minutes' END WHERE id=%s""",
            (body.persistent, body.preview),
        )
        save(db, body.preview, data, 30)
    return listing(user)


def fetch(user):
    with state() as db:
        rows = db.execute(
            """SELECT id,data,expires,due FROM relay_private.sources WHERE owner_id=%s
            AND due IS NOT NULL AND (expires IS NULL OR expires>now())""",
            (user,),
        ).fetchall()
        return [
            dict(
                **data,
                id=ident,
                expires=expires,
                overdue=not data["paused"]
                and (datetime.now(UTC) - due).total_seconds() > 15,
            )
            for ident, data, expires, due in rows
        ]


@app.get("/api/connections")
def listing(user=authenticated):
    return fetch(user)


@app.get("/api/demo")
def demo():
    return fetch("demo")


@app.delete("/api/connections/{ident}")
def forget(ident: str, user=authenticated):
    with state() as db:
        db.execute(
            "DELETE FROM relay_private.sources WHERE id=%s AND owner_id=%s",
            (ident, user),
        )
    return []


@app.post("/api/connections/{ident}/{action}")
def change(ident: str, action: str, body: dict, user=authenticated):
    with state() as db:
        row = db.execute(
            """SELECT data,credential FROM relay_private.sources WHERE id=%s AND owner_id=%s
          AND due IS NOT NULL AND (expires IS NULL OR expires>now()) FOR UPDATE""",
            (ident, user),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Monitor unavailable")
        data, secret = row
        if action in ("pause", "resume"):
            data.update(paused=action == "pause", late=0, fresh=0)
            if not data["paused"]:
                monitors.poll(data, unlock(user, secret))
            save(db, ident, data, 30)
        elif action == "review" and body.get("decision") in ("Approved", "Rejected"):
            report = next(
                (r for r in data["reports"] if r["id"] == body.get("report")), None
            )
            if not report:
                raise HTTPException(404, "Report unavailable")
            report.update(
                review=body["decision"], reviewed=datetime.now(UTC).isoformat()
            )
            db.execute(
                "UPDATE relay_private.sources SET data=%s WHERE id=%s",
                (Jsonb(data), ident),
            )
        else:
            raise HTTPException(400, "Unknown action")
    return listing(user)


def tick():
    with state() as db:
        db.execute("DELETE FROM relay_private.sources WHERE expires<=now()")
        row = db.execute("""SELECT id,owner_id,credential,data FROM relay_private.sources
            WHERE NOT paused AND due<=now() ORDER BY due LIMIT 1 FOR UPDATE SKIP LOCKED""").fetchone()
        if not row:
            return False
        ident, user, secret, data = row
        try:
            monitors.poll(data, unlock(user, secret))
        except Exception:  # noqa: BLE001 - keep provider errors and credentials private
            data.update(status="Worker error", paused=True)
        save(db, ident, data, 5 if user == "demo" else 30)
        return True


def setup_demo():
    params = discovery.endpoint(
        os.environ["RELAY_DEMO_URI"], os.getenv("RELAY_DEMO_PASSWORD", "")
    )
    graph = discovery.read(params)
    target = next(
        t
        for t in monitors.targets(graph)
        if t["label"] == "relay_lab.tracking_updates.published_at"
    )
    if any(n["schema"] != "relay_lab" for n in graph["nodes"]):
        raise ValueError("Demo observer must only see the demo schema")
    with state() as db:
        db.execute(
            """INSERT INTO relay_private.sources(id,owner_id,credential,data,due)
          VALUES ('lab','demo',%s,%s,now()) ON CONFLICT(id) DO NOTHING""",
            (
                cipher().encrypt(json.dumps(["demo", params]).encode()),
                Jsonb(monitors.initial(graph, target, 20)),
            ),
        )


if __name__ == "__main__":
    cipher()
    if os.getenv("RELAY_DEMO_URI"):
        setup_demo()
    while True:
        try:
            if not tick():
                time.sleep(1)
        except psycopg.Error:
            time.sleep(5)
