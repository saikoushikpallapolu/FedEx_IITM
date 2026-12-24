"""Loopback-only demo with a disposable PG17 cluster. Never deploy this runner."""

import os
import threading
import time
from copy import deepcopy
from datetime import UTC, datetime
from typing import Literal

import psycopg
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.app.workflow import discovery, monitors


def local(user):
    return psycopg.connect(
        host="127.0.0.1",
        port=55439,
        dbname="postgres",
        user=user,
        password=os.environ["PGPASSWORD"],
        connect_timeout=3,
    )


def observe(target=None):
    with local("relay_observer") as db:
        return discovery.inspect(db, target)


def main():
    graph = observe()
    target = next(
        t
        for t in monitors.targets(graph)
        if t["label"] == "relay_lab.tracking_updates.published_at"
    )
    data = monitors.initial(graph, target, 20)
    data.update(id="local", expires=None, overdue=False, controls=True)
    lock = threading.Lock()
    app = FastAPI(openapi_url=None)
    origin = "http://127.0.0.1:5175"
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin],
        allow_methods=["GET", "POST"],
        allow_headers=["X-Relay-Demo"],
    )

    @app.get("/api/demo")
    def sample():
        with lock:
            snapshot = deepcopy(data)
        if snapshot.get("attempt"):
            snapshot["overdue"] = (
                datetime.now(UTC) - datetime.fromisoformat(snapshot["attempt"])
            ).total_seconds() > 15
        return [snapshot]

    @app.post("/api/demo/feed/{action}")
    def control(action: Literal["stall", "resume"], request: Request):
        if (
            request.headers.get("origin") != origin
            or request.headers.get("x-relay-demo") != "local"
        ):
            raise HTTPException(403)
        with local("postgres") as db:
            db.execute(
                "UPDATE relay_lab.control SET stalled=%s WHERE id", (action == "stall",)
            )
        return {"stalled": action == "stall"}

    def produce():
        while True:
            try:
                with local("postgres") as db:
                    db.execute("SELECT relay_lab.heartbeat()")
                    stalled = db.execute(
                        "SELECT stalled FROM relay_lab.control WHERE id"
                    ).fetchone()[0]
                with lock:
                    data["stalled"] = stalled
            except psycopg.Error:
                with lock:
                    data.pop("stalled", None)
            time.sleep(5)

    def monitor():
        while True:
            try:
                with local("relay_observer") as db:
                    result = discovery.inspect(db, target["id"])
                    scan = db.execute(
                        "SELECT received_at FROM ONLY relay_lab.scans ORDER BY received_at DESC LIMIT 1"
                    ).fetchone()
                with lock:
                    data["attempt"] = result[1].isoformat()
                    monitors.record(data, *result)
                    data["samples"][-1]["scanAge"] = (
                        max(0, (result[1] - scan[0]).total_seconds()) if scan else None
                    )
            except (psycopg.Error, PermissionError, LookupError):
                with lock:
                    data.update(
                        status="Check database access", fresh=0, late=0, checks=[]
                    )
            time.sleep(5)

    for job in (produce, monitor):
        threading.Thread(target=job, daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=8095, access_log=False)


if __name__ == "__main__":
    main()
