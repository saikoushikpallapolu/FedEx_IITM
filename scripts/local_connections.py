"""Private loopback companion to local_shipment_demo. Never expose this server."""

import hashlib
import os
import re
import secrets
import threading
import time
from pathlib import Path

import psycopg
import uvicorn
from cryptography.fernet import Fernet
from fastapi import HTTPException, Request
from psycopg import sql
from psycopg.conninfo import make_conninfo

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "http://127.0.0.1:5175"


def browser_owner(request: Request):
    token = request.headers.get("authorization", "")
    if request.headers.get("origin") != ORIGIN or not re.fullmatch(
        "Bearer [a-f0-9]{64}", token
    ):
        raise HTTPException(401, "Open Relay on this computer.")
    return "browser-" + hashlib.sha256(token.encode()).hexdigest()


def configure():
    # Only initialize the disposable local rehearsal cluster. Never use a supplied URL here.
    directory = ROOT / ".relay" / "pgtest"
    admin = (directory / "password").read_text(encoding="utf-8-sig").strip()
    key = directory / "monitor.key"
    if not key.exists():
        with key.open("xb") as stream:
            stream.write(Fernet.generate_key())
    os.environ["RELAY_MONITOR_KEY"] = key.read_text().strip()
    os.environ["RELAY_WEB_ORIGIN"] = ORIGIN
    os.environ["RELAY_LOCAL_OBSERVER"] = admin
    local = {"host": "127.0.0.1", "port": 55439, "connect_timeout": 4}
    account = directory / "state-login"
    if not account.exists():
        with account.open("x") as stream:
            stream.write(secrets.token_hex(32))
    password = account.read_text().strip()
    with psycopg.connect(
        **local, dbname="postgres", user="postgres", password=admin, autocommit=True
    ) as db:
        if (
            db.execute(
                "SELECT FROM pg_roles WHERE rolname='relay_local_state'"
            ).fetchone()
            is None
        ):
            db.execute(
                sql.SQL("CREATE ROLE relay_local_state LOGIN PASSWORD {}").format(
                    sql.Literal(password)
                )
            )
        if (
            db.execute(
                "SELECT FROM pg_database WHERE datname='relay_local_state'"
            ).fetchone()
            is None
        ):
            db.execute("CREATE DATABASE relay_local_state OWNER relay_local_state")
    dsn = make_conninfo(
        **local, user="relay_local_state", password=password, dbname="relay_local_state"
    )
    with psycopg.connect(dsn, autocommit=True) as db:
        if (
            db.execute("SELECT to_regclass('relay_private.sources')").fetchone()[0]
            is None
        ):
            db.execute(
                (ROOT / "scripts/relay_state.sql").read_text(encoding="utf-8-sig")
            )
    os.environ["RELAY_STATE_DSN"] = dsn


def main():
    configure()
    from backend.app.workflow import connected

    connected.app.dependency_overrides[connected.owner] = browser_owner

    def poll():
        while True:
            try:
                if not connected.tick():
                    time.sleep(1)
            except psycopg.Error:
                time.sleep(5)

    threading.Thread(target=poll, daemon=True).start()
    uvicorn.run(connected.app, host="127.0.0.1", port=8096, access_log=False)


if __name__ == "__main__":
    main()
